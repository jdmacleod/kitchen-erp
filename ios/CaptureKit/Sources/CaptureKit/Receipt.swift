import Foundation

/// How a receipt's store was chosen, in the words `POST /receipts` uses.
public enum StoreSource: String, Codable, Sendable {
  /// The phone's guess, from where it was.
  case nearby
  /// Chosen or confirmed by the person.
  case person
}

/// The store a receipt is filed under. `id` is the server's, and nil for a name typed by
/// hand, which only labels the receipt on this phone.
public struct StoreChoice: Codable, Equatable, Sendable {
  public var id: UUID?
  public var name: String
  public var source: StoreSource

  public init(id: UUID?, name: String, source: StoreSource) {
    self.id = id
    self.name = name
    self.source = source
  }
}

/// What the phone keeps about one scanned receipt, beside its image.
public struct Receipt: Codable, Equatable, Identifiable, Sendable {
  public let id: UUID
  public let scannedAt: Date
  /// The label's date, which a person may change for an old receipt.
  public internal(set) var day: String
  public internal(set) var name: String
  public internal(set) var store: StoreChoice?
  public let pageCount: Int
  /// Of the image exactly as saved: its bytes never change, so a late retry is safe.
  public let sha256: String
  public let byteCount: Int
}
