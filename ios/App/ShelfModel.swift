import CaptureKit
import Foundation
import Observation

/// What the receipt list shows, kept in step with what is on the phone.
@MainActor @Observable
final class ShelfModel {
  enum Phase: Equatable {
    case opening
    case open
    /// The app's own storage could not be read, so nothing can be said about receipts.
    case unreadable
  }

  private(set) var phase = Phase.opening
  private(set) var shelf = Shelf()
  private(set) var recovery = Recovery()

  private let open: () async throws -> ReceiptStore
  private var store: ReceiptStore?
  /// Two attempts at once would each settle the same interrupted saves.
  private var isStarting = false

  init(open: @escaping () async throws -> ReceiptStore) {
    self.open = open
  }

  func start() async {
    guard store == nil, !isStarting else { return }
    isStarting = true
    defer { isStarting = false }
    phase = .opening
    do {
      let store = try await open()
      recovery = try await store.recover()
      shelf = try await store.contents()
      self.store = store  // only once read, so that "Try again" starts over
      phase = .open
    } catch {
      phase = .unreadable
    }
  }

  /// The person has read what an interrupted save came to.
  func acknowledgeRecovery() async {
    for id in recovery.incomplete { try? await store?.discardIncomplete(id) }
    recovery = Recovery()
  }
}
