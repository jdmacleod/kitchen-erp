import Foundation

/// A store the household knows, as `GET /capture/stores` gives it.
public struct Store: Decodable, Equatable, Identifiable, Sendable {
  public let id: UUID
  /// Names the receipt. A vendor with several locations has one `Store` for each.
  public let vendorName: String
  public let locationName: String
  public let latitude: Double
  public let longitude: Double
  /// Made on this phone and not yet decided, so `id` is the phone's own.
  public let isNew: Bool

  /// A new store, so that a second visit finds it. Nil when its place isn't known.
  public init?(_ new: NewStore) {
    guard let place = new.place else { return nil }
    id = new.id
    vendorName = new.label
    locationName = new.detail ?? ""
    latitude = place.latitude
    longitude = place.longitude
    isNew = true
  }

  private enum CodingKeys: String, CodingKey {
    case id
    case vendorName = "vendor_name"
    case locationName = "location_name"
    case latitude = "lat"
    case longitude = "lon"
  }

  public init(from decoder: any Decoder) throws {
    let values = try decoder.container(keyedBy: CodingKeys.self)
    id = try values.decode(UUID.self, forKey: .id)
    vendorName = try values.decode(String.self, forKey: .vendorName)
    locationName = try values.decode(String.self, forKey: .locationName)
    latitude = try Self.degrees(values, .latitude, limit: 90)
    longitude = try Self.degrees(values, .longitude, limit: 180)
    isNew = false
  }

  /// The server writes decimals as text.
  private static func degrees(
    _ values: KeyedDecodingContainer<CodingKeys>, _ key: CodingKeys, limit: Double
  ) throws -> Double {
    guard let number = Double(try values.decode(String.self, forKey: key)), abs(number) <= limit
    else {
      throw DecodingError.dataCorruptedError(
        forKey: key, in: values, debugDescription: "not a position in degrees")
    }
    return number
  }

  /// This store as a receipt's. `source` says who chose it.
  public func choice(_ source: StoreSource) -> StoreChoice {
    isNew
      ? StoreChoice(
        id: nil, newStore: id, name: vendorName,
        location: locationName.isEmpty ? nil : locationName, source: source)
      : StoreChoice(id: id, name: vendorName, location: locationName, source: source)
  }
}

/// The last good store list, kept as the server sent it. It is used however old it is.
public struct StoreList: Sendable {
  private struct Body: Decodable {
    let items: [Store]
    /// Missing from a server older than this.
    let decided: [Decision]?
  }

  private let file: URL

  /// `root` is the app's own folder, the one `ReceiptStore` uses.
  public init(root: URL) {
    file = root.appending(path: "stores.json")
  }

  /// When the list last came from the server. Nil until one has.
  public var updatedAt: Date? {
    let facts = try? FileManager.default.attributesOfItem(atPath: file.path)
    return facts?[.modificationDate] as? Date
  }

  /// Empty until a list has been kept.
  public func read() throws -> [Store] {
    do {
      return try Self.decode(Data(contentsOf: file))
    } catch CocoaError.fileReadNoSuchFile {
      return []
    }
  }

  /// What became of this phone's new stores, as the kept list says.
  public func decisions() -> [Decision] {
    guard let data = try? Data(contentsOf: file) else { return [] }
    return (try? JSONDecoder().decode(Body.self, from: data))?.decided ?? []
  }

  /// Keeps a new list. One that can't be understood is refused, and the last one stays.
  @discardableResult
  public func replace(with body: Data) throws -> [Store] {
    let stores = try Self.decode(body)
    try FileManager.default.createDirectory(
      at: file.deletingLastPathComponent(), withIntermediateDirectories: true)
    try DiskFiles().write(body, to: file)
    var values = URLResourceValues()
    values.isExcludedFromBackup = true
    var kept = file
    try kept.setResourceValues(values)
    return stores
  }

  static func isReadable(_ body: Data) -> Bool { (try? decode(body)) != nil }

  private static func decode(_ body: Data) throws -> [Store] {
    try JSONDecoder().decode(Body.self, from: body).items
  }
}
