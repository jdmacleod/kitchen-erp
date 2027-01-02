import CaptureKit
import Foundation
import Observation

/// The phone's connection to the household's server, and the sending that goes on over it.
@MainActor @Observable
final class SyncModel {
  enum ConnectProblem: Error, Equatable {
    case code(ConnectionError)
    case server(ServerTrouble)
    case notKept
  }

  private(set) var connection: Connection?
  private(set) var isSyncing = false
  /// Why the last round stopped. Nil after a good one.
  private(set) var trouble: ServerTrouble?
  /// The receipt being sent now.
  private(set) var sending: UUID?
  private(set) var storesUpdatedAt: Date?

  private struct Files {
    let receipts: ReceiptStore
    let stores: StoreList
    /// False for samples, which must never touch the real token.
    let usesVault: Bool
  }

  private var files: Files?
  private var running: Task<SyncReport, Never>?
  private var wantsAnother = false
  private var retry: Task<Void, Never>?
  private var failures = 0

  /// Set by the list: whether a receipt is still being named, and what to do after a change.
  @ObservationIgnored var isHeld: (UUID) -> Bool = { _ in false }
  @ObservationIgnored var onChange: () async -> Void = {}
  @ObservationIgnored var onStores: ([Store]) -> Void = { _ in }

  func open(receipts: ReceiptStore, stores: StoreList, usesVault: Bool) throws {
    if usesVault { connection = try ConnectionVault.load() }
    files = Files(receipts: receipts, stores: stores, usesVault: usesVault)
    storesUpdatedAt = stores.updatedAt
  }

  /// Connects with a scanned code, once the server has proved itself and taken the token.
  func connect(code: String) async throws(ConnectProblem) {
    guard let files else { throw .notKept }
    let new: Connection
    do { new = try Connection(code: code) } catch { throw .code(error) }
    let server = Server(new)
    do {
      try await server.prove()
      _ = try await server.stores()
    } catch { throw .server(error) }
    if files.usesVault {
      do { try ConnectionVault.save(new) } catch { throw .notKept }
    }
    connection = new
    trouble = nil
    Task { await sync() }
  }

  /// Forgets the server. Receipts stay, and wait for the next one. False if the token is
  /// still in the Keychain.
  func disconnect() -> Bool {
    if files?.usesVault == true {
      do { try ConnectionVault.clear() } catch { return false }
    }
    retry?.cancel()
    running?.cancel()  // what it hasn't sent waits for the next server
    connection = nil
    trouble = nil
    return true
  }

  /// Sends what is waiting. Asked for again while it runs, it goes round once more.
  func sync() async {
    guard let connection, let files else { return }
    guard !isSyncing else {
      wantsAnother = true
      return
    }
    retry?.cancel()
    isSyncing = true
    repeat {
      wantsAnother = false
      let round = Sync(
        server: Server(connection), receipts: files.receipts, storeList: files.stores)
      let work = Task {
        await round.run(
          claim: { [weak self] id in await self?.claim(id, for: connection) ?? false },
          progress: { [weak self] in await self?.step() })
      }
      running = work
      let report = await work.value
      running = nil
      // Disconnected meanwhile: what this round met no longer matters.
      guard self.connection?.tokenID == connection.tokenID else { break }
      trouble = report.trouble
      if let stores = report.stores {
        onStores(stores)
        storesUpdatedAt = files.stores.updatedAt
      }
    } while wantsAnother && trouble == nil
    isSyncing = false
    // Another server was connected while this was stopping, and has had no round yet.
    if let current = self.connection, current.tokenID != connection.tokenID {
      Task { await sync() }
    } else {
      planRetry()
    }
  }

  func appLeft() {
    retry?.cancel()
  }

  /// Takes a receipt for sending, in one step with the check that nobody is naming it. A
  /// round for a server that is no longer the connected one gets none.
  private func claim(_ id: UUID, for server: Connection) -> Bool {
    guard connection?.tokenID == server.tokenID, !isHeld(id) else { return false }
    sending = id
    return true
  }

  private func step() async {
    sending = nil
    await onChange()
  }

  /// Tries again by itself only for troubles that pass, with growing gaps.
  private func planRetry() {
    guard trouble == .unreachable || trouble == .unwell else {
      failures = 0
      return
    }
    let gaps = [30, 60, 120, 300, 900]
    let gap = gaps[min(failures, gaps.count - 1)]
    failures += 1
    retry = Task { [weak self] in
      try? await Task.sleep(for: .seconds(gap))
      guard !Task.isCancelled else { return }
      // Apart from this task, which a new round cancels.
      Task { await self?.sync() }
    }
  }
}
