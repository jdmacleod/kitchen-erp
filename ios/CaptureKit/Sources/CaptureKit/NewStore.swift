import Foundation

/// A store the household doesn't have yet, as it was met on this phone (docs/spec/19, 6D).
/// What is here goes to the server with its receipts and never changes, so a retry says
/// the same. It becomes a store only when a person adds it there.
public struct NewStore: Codable, Equatable, Identifiable, Sendable {
  /// Where the phone was. Kept until the store is decided, and then forgotten.
  public struct Place: Codable, Equatable, Sendable {
    public let latitude: Double
    public let longitude: Double
    public let accuracy: Double
  }

  /// Also the word in the label of one without a name: `2026-12-27-new-store`.
  public static let unnamed = "New store"

  /// Ties several receipts, and retries, to one new store.
  public let id: UUID
  /// The receipt prints it, so it can be left out.
  public var name: String?
  public let place: Place?
  /// The day it was met, which tells two without names apart.
  public let day: String
  /// A receipt of it has reached the server, which will say what becomes of it.
  var isSent = false

  /// `fix` is left out when it is too rough or too old to put a pin by.
  public init(fix: Fix?, at moment: Date, day: String) {
    id = UUID()
    self.day = day
    place = fix.flatMap {
      StoreFinder.canPlace($0, at: moment)
        ? Place(latitude: $0.latitude, longitude: $0.longitude, accuracy: $0.accuracy) : nil
    }
  }

  /// Tidied as the server does it: one line, and not endless.
  public mutating func call(_ text: String) {
    let words = text.split { $0.isWhitespace || $0.isNewline }
    name = words.isEmpty ? nil : String(words.joined(separator: " ").prefix(200))
  }

  var label: String { name ?? Self.unnamed }
  var detail: String? { name == nil ? day : nil }

  public var choice: StoreChoice {
    StoreChoice(id: nil, newStore: id, name: label, location: detail, source: .person)
  }
}

/// What a person decided about a new store, as `GET /capture/stores` gives it.
public struct Decision: Decodable, Equatable, Sendable {
  public let newStore: UUID
  /// The real store. Nil when it was not a store.
  public let store: UUID?

  private enum CodingKeys: String, CodingKey {
    case newStore = "new_store_id"
    case store = "vendor_location_id"
  }
}

/// New stores are kept in one file beside the receipts, and out of device backups.
extension ReceiptStore {
  public func newStores() throws -> [NewStore] {
    let data: Data
    do {
      data = try Data(contentsOf: newStoresFile)
    } catch CocoaError.fileReadNoSuchFile {
      return []
    }
    // One that can't be understood costs the places, never a receipt.
    return (try? JSONDecoder().decode([NewStore].self, from: data)) ?? []
  }

  func keep(_ stores: [NewStore]) throws {
    guard try stores != newStores() else { return }
    try files.write(JSONEncoder().encode(stores), to: newStoresFile)
    var values = URLResourceValues()
    values.isExcludedFromBackup = true
    var kept = newStoresFile
    try kept.setResourceValues(values)
  }

  /// The server has a receipt of it, so it now waits for a decision.
  func markSent(newStore id: UUID) throws {
    try keep(newStores().map { $0.id == id ? with($0) { $0.isSent = true } : $0 })
  }

  /// Forgets those no receipt uses and the server never heard of, as when another store was
  /// chosen after all.
  public func forgetUnusedNewStores() throws {
    let used = Set(try contents().receipts.compactMap(\.store?.newStore))
    try keep(newStores().filter { $0.isSent || used.contains($0.id) })
  }

  /// Gives receipts the store their new one became, or none, and forgets the new one. Safe to
  /// repeat: a receipt saved meanwhile under the old id is put right next time.
  public func settle(_ decisions: [Decision], in stores: [Store]) throws {
    let outcomes = Dictionary(
      decisions.map { decision in
        (decision.newStore, stores.first { $0.id == decision.store })
      }, uniquingKeysWith: { first, _ in first })
    guard !outcomes.isEmpty else { return }
    for receipt in try contents().receipts {
      guard let choice = receipt.store, let id = choice.newStore, let outcome = outcomes[id]
      else { continue }
      try relabel(receipt.id, as: outcome?.choice(choice.source))
    }
    // Last, so that one cut short is finished next time.
    try keep(newStores().filter { outcomes[$0.id] == nil })
  }

  private func with(_ store: NewStore, _ edit: (inout NewStore) -> Void) -> NewStore {
    var copy = store
    edit(&copy)
    return copy
  }
}
