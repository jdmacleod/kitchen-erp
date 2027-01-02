import Foundation

/// How a receipt's store was chosen, in the words `POST /receipts` uses.
public enum StoreSource: String, Codable, Sendable {
  /// The phone's guess, from where it was.
  case nearby
  /// Chosen or confirmed by the person.
  case person
}

/// The store a receipt is filed under. `id` is the server's, and nil for a name typed by
/// hand, which only labels the receipt on this phone, and for a new store.
public struct StoreChoice: Codable, Equatable, Sendable {
  public var id: UUID?
  /// The phone's own id for a store the server doesn't have yet (`NewStore`).
  public var newStore: UUID?
  public var name: String
  /// Which of a vendor's locations, when the server's list says.
  public var location: String?
  public var source: StoreSource

  /// The same place, whoever chose it. A typed name has no id, so its label decides.
  public func isSamePlace(as other: StoreChoice) -> Bool {
    if id != nil || other.id != nil { return id == other.id }
    if newStore != nil || other.newStore != nil { return newStore == other.newStore }
    return ReceiptName.slug(name) == ReceiptName.slug(other.name)
  }

  public init(
    id: UUID?, newStore: UUID? = nil, name: String, location: String? = nil, source: StoreSource
  ) {
    self.id = id
    self.newStore = newStore
    self.name = name
    self.location = location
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
  /// The server's id for it, once the server has it.
  public internal(set) var document: UUID?
  public internal(set) var sentAt: Date?
  public internal(set) var refusal: RefusalReason?
  /// The server has the receipt, but didn't take the store sent with it: it had the receipt
  /// already, or no longer knows the store.
  public var isStoreDropped: Bool { storeDropped == true }
  var storeDropped: Bool?

  /// Where a receipt has got to. Sending is the app's to show: it doesn't outlast a launch.
  public enum State: Equatable, Sendable {
    case waiting
    case onServer
    case needsAttention(RefusalReason)
  }

  public var state: State {
    if document != nil { return .onServer }
    if let refusal { return .needsAttention(refusal) }
    return .waiting
  }
}
