import Foundation

/// What one round with the server came to.
public struct SyncReport: Equatable, Sendable {
  public var sent = 0
  public var refused = 0
  /// Why the round stopped early, or that some receipts must be tried again.
  public var trouble: ServerTrouble?
  /// The household's stores, when the server gave a list.
  public var stores: [Store]?
  /// With the address that answered first, and any the server has added.
  public var connection: Connection?

  public init() {}
}

/// Sends what is waiting, oldest first and one at a time (docs/spec/19, 6C).
public struct Sync: Sendable {
  private let connection: Connection
  private let receipts: ReceiptStore
  private let storeList: StoreList
  private let exchange: Server.Exchange

  public init(
    _ connection: Connection, receipts: ReceiptStore, storeList: StoreList,
    exchange: @escaping Server.Exchange = Server.overTheNetwork
  ) {
    self.connection = connection
    self.receipts = receipts
    self.storeList = storeList
    self.exchange = exchange
  }

  /// `claim` is asked before each receipt is sent, and answers false to leave it for later,
  /// as while its store is still being chosen. `progress` follows each one.
  public func run(
    claim: @Sendable (UUID) async -> Bool, progress: @Sendable () async -> Void
  ) async -> SyncReport {
    var report = SyncReport()
    do {
      let found = try await Server.find(connection, exchange: exchange)
      let server = Server(found, exchange: exchange)
      report.connection = found
      do {
        let list = try await server.stores()
        report.connection = found.learning(from: list)
        report.stores = try? storeList.replace(with: list)
      } catch ServerTrouble.unwell {
        // Receipts don't wait for the list: the last one still serves.
        report.trouble = .unwell
      }
      for id in try await waiting() {
        try Task.checkCancellation()
        guard await claim(id) else { continue }
        // Read after the claim, so that what is sent is what was last chosen.
        if let receipt = try await waiting(id), let image = await receipts.image(of: receipt) {
          try await send(receipt, image, to: server, &report)
        }
        await progress()
      }
    } catch let trouble as ServerTrouble {
      report.trouble = trouble
    } catch {
      report.trouble = .unwell
    }
    await progress()
    return report
  }

  private func send(
    _ receipt: Receipt, _ image: Data, to server: Server, _ report: inout SyncReport
  ) async throws {
    do {
      switch try await server.send(receipt, image: image) {
      case .accepted(let document, let storeDropped):
        try await receipts.markSent(
          receipt.id, document: document, storeDropped: storeDropped, at: .now)
        report.sent += 1
      case .refused(let reason):
        try await receipts.markRefused(receipt.id, reason)
        report.refused += 1
      }
    } catch ServerTrouble.unwell {
      // It may be this receipt that upsets it, so the others still get their turn.
      report.trouble = .unwell
    }
  }

  private func waiting() async throws -> [UUID] {
    try await receipts.contents().receipts.reversed().filter { $0.state == .waiting }.map(\.id)
  }

  private func waiting(_ id: UUID) async throws -> Receipt? {
    try await receipts.contents().receipts.first { $0.id == id && $0.state == .waiting }
  }
}
