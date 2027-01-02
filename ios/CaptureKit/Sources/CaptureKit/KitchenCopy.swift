import Foundation

/// Whether the server lets this phone carry the recipes.
public enum KitchenAccess: Equatable, Sendable {
  case allowed
  /// The phone may send receipts only. Someone allows recipes on the web.
  case notAllowed
  /// A server older than this.
  case notOffered
}

/// What the phone carries of the household's kitchen (docs/spec/21, "The copy"), kept as the
/// server sent it, with the protection a receipt has: unreadable while the phone is locked,
/// and never in a backup.
public struct KitchenCopy: Sendable {
  enum Part: String, CaseIterable {
    case recipes
    case ingredients
  }

  private struct Facts: Codable {
    var tags: [String: String] = [:]
    var checkedAt: Date?
  }

  private struct List<Item: Decodable>: Decodable { let items: [Item] }

  private let folder: URL

  /// `root` is the app's own folder, the one `ReceiptStore` uses.
  public init(root: URL) {
    folder = root.appending(path: "kitchen", directoryHint: .isDirectory)
  }

  /// When the server last said that this is how things are. Nil without a copy.
  public var checkedAt: Date? { (try? facts())?.checkedAt }

  /// Nil until the server has given one. Throws when there is one that can't be read just
  /// now, as on a locked phone. Takes a moment, so never on the main actor.
  public func read() throws -> RecipeBook? {
    guard try facts().checkedAt != nil else { return nil }
    return RecipeBook(
      recipes: try Self.decode(Data(contentsOf: file(.recipes))),
      ingredients: try Self.decode(Data(contentsOf: file(.ingredients))))
  }

  /// What to ask with, so that an unchanged part isn't sent again. Nil if its file is gone.
  func tag(of part: Part) -> String? {
    FileManager.default.fileExists(atPath: file(part).path)
      ? (try? facts())?.tags[part.rawValue] : nil
  }

  /// Keeps one part. What can't be understood is refused, and the last one stays.
  func replace(_ part: Part, with body: Data, tag: String?) throws {
    switch part {
    case .recipes: _ = try Self.decode(body) as [Recipe]
    case .ingredients: _ = try Self.decode(body) as [Ingredient]
    }
    try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
    var values = URLResourceValues()
    values.isExcludedFromBackup = true
    var kept = folder
    try kept.setResourceValues(values)
    try DiskFiles().write(body, to: file(part))
    // After the file: cut short between the two, the part is only fetched once more.
    var facts = (try? facts()) ?? Facts()
    facts.tags[part.rawValue] = tag
    try write(facts)
  }

  /// Keeps a whole copy at once, as samples do.
  public func keep(recipes: Data, ingredients: Data, at moment: Date) throws {
    try replace(.recipes, with: recipes, tag: nil)
    try replace(.ingredients, with: ingredients, tag: nil)
    try markChecked(at: moment)
  }

  /// Every part is as the server has it now.
  func markChecked(at moment: Date) throws {
    var facts = try facts()
    facts.checkedAt = moment
    try write(facts)
  }

  /// Leaves nothing of it on the phone: its access was removed, or it was disconnected.
  public func forget() throws {
    do { try FileManager.default.removeItem(at: folder) } catch CocoaError.fileNoSuchFile {}
  }

  private func file(_ part: Part) -> URL { folder.appending(path: "\(part.rawValue).json") }
  private var factsFile: URL { folder.appending(path: "facts.json") }

  private func facts() throws -> Facts {
    do {
      return try JSONDecoder().decode(Facts.self, from: Data(contentsOf: factsFile))
    } catch CocoaError.fileReadNoSuchFile { return Facts() }
  }

  private func write(_ facts: Facts) throws {
    try DiskFiles().write(JSONEncoder().encode(facts), to: factsFile)
  }

  private static func decode<Item: Decodable>(_ body: Data) throws -> [Item] {
    let decoder = JSONDecoder()
    decoder.keyDecodingStrategy = .convertFromSnakeCase
    return try decoder.decode(List<Item>.self, from: body).items
  }
}

extension Server {
  enum PartAnswer: Equatable {
    case new(Data, tag: String?)
    case unchanged
    case notAllowed
    case notOffered
  }

  /// One part of the copy, unless it is as it was. Call `prove` first.
  func part(_ part: KitchenCopy.Part, known tag: String?) async throws(ServerTrouble)
    -> PartAnswer
  {
    var request = request("phone/\(part.rawValue)", method: "GET")
    request.timeoutInterval = 60
    request.setValue(tag, forHTTPHeaderField: "If-None-Match")
    // The phone keeps its own copy, so nothing between may answer with an older one.
    request.cachePolicy = .reloadIgnoringLocalCacheData
    let (data, response) = try await ask(request, nil)
    switch response.statusCode {
    case 200: return .new(data, tag: response.value(forHTTPHeaderField: "ETag"))
    case 304: return .unchanged
    case 401: throw .refusedToken
    case 403: return .notAllowed
    case 404: return .notOffered
    default: throw .unwell
    }
  }

  /// Brings the copy up to date. Without leave it is taken off the phone.
  func refresh(_ copy: KitchenCopy, at moment: Date = .now) async throws -> KitchenAccess {
    for part in KitchenCopy.Part.allCases {
      switch try await self.part(part, known: copy.tag(of: part)) {
      case .new(let body, let tag): try copy.replace(part, with: body, tag: tag)
      case .unchanged: continue
      case .notAllowed:
        try copy.forget()
        return .notAllowed
      case .notOffered: return .notOffered
      }
    }
    try copy.markChecked(at: moment)
    return .allowed
  }
}
