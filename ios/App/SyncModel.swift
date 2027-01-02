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
  private var running: Task<Void, Never>?
  private var wantsAnother = false
  private var isAppAway = false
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

  /// Sends what is waiting. Asked for again while it runs, it goes round once more. Cut
  /// short, by the caller or by iOS once the app is left, it leaves receipts waiting.
  func sync() async {
    guard let connection, let files else { return }
    let task: Task<Void, Never>
    if let running {
      wantsAnother = true
      task = running
    } else {
      task = Task { await goRound(connection, files) }
      running = task
    }
    await withTaskCancellationHandler {
      await task.value
    } onCancel: {
      task.cancel()
    }
  }

  private func goRound(_ connection: Connection, _ files: Files) async {
    let extraTime = ExtraTime { [weak self] in self?.running?.cancel() }
    defer { extraTime.end() }
    retry?.cancel()
    isSyncing = true
    var quickTries = 3
    repeat {
      wantsAnother = false
      let round = Sync(
        server: Server(connection), receipts: files.receipts, storeList: files.stores)
      let report = await round.run(
        claim: { [weak self] id in await self?.claim(id, for: connection) ?? false },
        progress: { [weak self] in await self?.step() })
      // Disconnected meanwhile: what this round met no longer matters.
      guard self.connection?.tokenID == connection.tokenID, !Task.isCancelled else { break }
      trouble = report.trouble
      if let stores = report.stores {
        onStores(stores)
        storesUpdatedAt = files.stores.updatedAt
      }
    } while await shouldGoAgain(&quickTries)
    isSyncing = false
    running = nil
    // Asked for while this was being cut short: by the app coming back, or by connecting
    // to a server that has had no round yet.
    let isOwedRound = Task.isCancelled && wantsAnother && !isAppAway
    if isOwedRound || self.connection.map({ $0.tokenID != connection.tokenID }) == true {
      Task { await sync() }
    } else if !Task.isCancelled {
      planRetry()
    }
  }

  /// Whether to go round once more at once. Away, there is no later to leave a dropped
  /// connection to, only the little time iOS gives, so it is tried again within that.
  private func shouldGoAgain(_ quickTries: inout Int) async -> Bool {
    if trouble == nil { return wantsAnother }
    guard isAppAway, trouble == .unreachable, quickTries > 0 else { return false }
    quickTries -= 1
    try? await Task.sleep(for: .seconds(2))
    return !Task.isCancelled
  }

  func appLeft() {
    isAppAway = true
    retry?.cancel()
  }

  func appReturned() {
    isAppAway = false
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
    guard !isAppAway else { return }  // returning tries at once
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
