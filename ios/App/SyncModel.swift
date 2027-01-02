import CaptureKit
import Foundation
import Observation
import UIKit

/// The phone's connection to the household's server, and the sending that goes on over it.
@MainActor @Observable
final class SyncModel {
  /// A scanned code on its way to being the connection.
  struct Joining: Equatable {
    enum Step: Equatable {
      /// Saying why iOS is about to ask about the local network.
      case explaining
      /// Kept from before the app was last closed, and not tried since.
      case ready
      case trying
      case failed(Problem)
    }

    enum Problem: Error, Equatable {
      case absent(Absence)
      case server(ServerTrouble)
      case notKept
    }

    let connection: Connection
    var step: Step
    /// Whether it is still there after the app closes.
    var isKept: Bool
  }

  private(set) var joining: Joining?
  private(set) var connection: Connection?
  private(set) var isSyncing = false
  /// Why the last round stopped. Nil after a good one.
  private(set) var trouble: ServerTrouble?
  /// Why it couldn't be reached, when that is the trouble.
  private(set) var absence: Absence?
  /// The receipt being sent now.
  private(set) var sending: UUID?
  /// When the store list last came. Settings shows it.
  private(set) var storesUpdatedAt: Date?
  /// Whether this phone may carry the recipes. Nil until the server has said.
  private(set) var kitchenAccess: KitchenAccess?
  /// Whether the server has answered since the app opened.
  private var hasAnswered = false
  /// When the server last proved itself, even if the connection dropped right after.
  private(set) var reachedAt: Date?

  /// iOS doesn't say, so this is what connecting has shown.
  var localNetwork: Grant {
    if absence == .notAllowed || joining?.step == .failed(.absent(.notAllowed)) { return .off }
    if hasAnswered, connection?.isOnLocalNetwork == true { return .on }
    return UserDefaults.standard.bool(forKey: Self.explained) ? .unknown : .notAsked
  }

  private struct Files {
    let receipts: ReceiptStore
    let stores: StoreList
    let kitchen: KitchenCopy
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
  /// The recipes on the phone may have changed, or gone.
  @ObservationIgnored var onKitchen: () async -> Void = {}

  func open(
    receipts: ReceiptStore, stores: StoreList, kitchen: KitchenCopy, usesVault: Bool,
    sample: Connection? = nil
  ) throws {
    if !usesVault { connection = sample }
    if usesVault {
      connection = try ConnectionVault.load(.household)
      if let scanned = try ConnectionVault.load(.scanned), joining == nil {
        joining = Joining(
          connection: scanned, step: needsExplaining(scanned) ? .explaining : .ready, isKept: true)
      }
    }
    files = Files(receipts: receipts, stores: stores, kitchen: kitchen, usesVault: usesVault)
    storesUpdatedAt = stores.updatedAt
    // A phone from before this was kept has only the list to go by.
    let kept = usesVault ? UserDefaults.standard.object(forKey: Self.reached) as? Date : nil
    reachedAt = [kept, stores.updatedAt].compactMap(\.self).max()
  }

  /// Takes a scanned code. iOS asks about the local network the first time, so it is
  /// explained before that.
  func join(code: String) throws(ConnectionError) {
    let new = try Connection(code: code)
    let isExplained = !needsExplaining(new)
    joining = Joining(
      connection: new, step: isExplained ? .ready : .explaining, isKept: keep(new))
    if isExplained { tryJoining() }
  }

  /// Keeps a scanned code until it connects. Samples never touch the Keychain.
  private func keep(_ scanned: Connection) -> Bool {
    guard files?.usesVault == true else { return true }
    do { try ConnectionVault.save(scanned, as: .scanned) } catch { return false }
    return true
  }

  private func needsExplaining(_ new: Connection) -> Bool {
    new.isOnLocalNetwork
      && (files?.usesVault == false || !UserDefaults.standard.bool(forKey: Self.explained))
  }

  private static let explained = "hasExplainedLocalNetwork"

  /// Connects, once the server has proved itself and taken the token. Also "Try again".
  func tryJoining() {
    guard let new = joining?.connection, joining?.step != .trying else { return }
    joining?.step = .trying
    if joining?.isKept == false { joining?.isKept = keep(new) }
    UserDefaults.standard.set(true, forKey: Self.explained)
    Task {
      do throws(Joining.Problem) {
        let found = try await prove(new)
        guard joining?.connection == new else { return }  // given up meanwhile
        if files?.usesVault == true {
          do { try ConnectionVault.save(found, as: .household) } catch { throw .notKept }
        }
        stopJoining()
        connection = found
        noteAnswer()
        clearTrouble()
        await sync()
      } catch {
        if joining?.connection == new { joining?.step = .failed(error) }
      }
    }
  }

  /// Forgets a code that hasn't connected.
  func stopJoining() {
    joining = nil
    if files?.usesVault == true { try? ConnectionVault.clear(.scanned) }
  }

  /// Gives the connection with the address that answered first.
  private func prove(_ new: Connection) async throws(Joining.Problem) -> Connection {
    // Also waits while iOS asks about the local network.
    let absence = await Self.absence(of: new)
    if let absence, absence == .notAllowed || absence == .noWiFi, new.isOnlyOnLocalNetwork {
      throw .absent(absence)
    }
    do {
      let found = try await Server.find(new)
      return found.learning(from: try await Server(found).stores())
    } catch .unreachable {
      if let absence { throw .absent(absence) }
      throw .absent(await Self.absence(of: new) ?? .noAnswer)
    } catch { throw .server(error) }
  }

  /// Looks for the server at an address the person typed. It is kept only once the server
  /// has answered there; a code still on its way is simply tried with it.
  func move(to typed: String) async throws(MoveProblem) {
    do {
      if let joining {
        let new = try joining.connection.moved(to: typed)
        self.joining = Joining(connection: new, step: .ready, isKept: keep(new))
        return tryJoining()
      }
      guard let old = connection else { return }
      let new = try old.moved(to: typed)
      let found: Connection
      do { found = try await provenAtFirst(new) } catch { throw MoveProblem.server(error) }
      guard connection?.tokenID == found.tokenID else { return }
      remember(found)
    } catch let problem as ConnectionError {
      throw .address(problem)
    } catch let problem as MoveProblem {
      throw problem
    } catch {
      throw .server(.notKept)
    }
    await sync()
  }

  enum MoveProblem: Error, Equatable {
    case address(ConnectionError)
    case server(Joining.Problem)
  }

  /// The typed address itself, not another that happens to answer.
  private func provenAtFirst(_ new: Connection) async throws(Joining.Problem) -> Connection {
    if let absence = await Self.absence(of: new) { throw .absent(absence) }
    do { try await Server(new).prove() } catch { throw .server(error) }
    return new
  }

  private static let reached = "serverReachedAt"

  private func noteAnswer() {
    hasAnswered = true
    reachedAt = .now
    if files?.usesVault == true { UserDefaults.standard.set(reachedAt, forKey: Self.reached) }
  }

  private func remember(_ found: Connection) {
    guard found != connection else { return }
    connection = found
    // If it can't be written now, as on a locked phone, the next round learns it again.
    if files?.usesVault == true { try? ConnectionVault.save(found, as: .household) }
  }

  /// While iOS has a question on the screen, the app isn't active.
  private static func absence(of connection: Connection) async -> Absence? {
    await absence(at: connection.address)
  }

  static func absence(at address: URL) async -> Absence? {
    await Reach.absence(at: address) {
      await MainActor.run { UIApplication.shared.applicationState != .active }
    }
  }

  /// What a check looks at: the server, or the code that hasn't connected.
  var checked: Connection? { connection ?? joining?.connection }

  /// After a check that found nothing wrong.
  func carryOn() {
    if connection == nil { tryJoining() } else { Task { await sync() } }
  }

  private func clearTrouble() {
    trouble = nil
    absence = nil
  }

  /// Forgets the server. Receipts stay, and wait for the next one. False if the token is
  /// still in the Keychain.
  func disconnect() -> Bool {
    if files?.usesVault == true {
      do { try ConnectionVault.clear(.household) } catch { return false }
    }
    retry?.cancel()
    running?.cancel()  // what it hasn't sent waits for the next server
    connection = nil
    kitchenAccess = nil
    clearTrouble()
    forgetKitchen()
    return true
  }

  /// The recipes belong to the household's server, so they go with the connection.
  private func forgetKitchen() {
    try? files?.kitchen.forget()
    Task { await onKitchen() }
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
      // As it is now, with any address the last round learned.
      let asked = self.connection ?? connection
      let round = Sync(
        asked, receipts: files.receipts, storeList: files.stores, kitchen: files.kitchen)
      let report = await round.run(
        claim: { [weak self] id in await self?.claim(id, for: connection) ?? false },
        progress: { [weak self] in await self?.step() })
      // Before the connection is looked at, since it can change during any wait.
      await onKitchen()
      // Disconnected meanwhile: what this round met no longer matters.
      guard let kept = self.connection, kept.tokenID == connection.tokenID else {
        forgetKitchen()  // it may have been writing as the connection was removed
        break
      }
      if let access = report.kitchen { kitchenAccess = access }
      guard !Task.isCancelled else { break }
      if let found = report.connection {
        noteAnswer()
        remember(kept.after(found, from: asked))
      }
      trouble = report.trouble
      absence = await whyAbsent(connection)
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

  /// Asked only in front, where there is someone to read it.
  private func whyAbsent(_ connection: Connection) async -> Absence? {
    guard trouble == .unreachable, !isAppAway else { return nil }
    return await Self.absence(of: connection) ?? .noAnswer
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
    // Perhaps from the Settings app, where it was sent to allow this.
    if joining?.step == .failed(.absent(.notAllowed)) { tryJoining() }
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
