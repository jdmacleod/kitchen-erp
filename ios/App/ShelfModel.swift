import CaptureKit
import CoreGraphics
import Foundation
import Observation
import UIKit

/// What the receipt list shows, kept in step with what is on the phone.
@MainActor @Observable
final class ShelfModel {
  enum Phase: Equatable {
    case opening
    case open
    /// The app's own storage could not be read, so nothing can be said about receipts.
    case unreadable
  }

  /// A finished scan, held until it is on the disk so that a failed save can be tried again.
  struct Scan {
    let pageCount: Int
    let scannedAt: Date
    /// Makes one page's JPEG, which takes a moment, so it is asked for as it is saved.
    let page: @MainActor @Sendable (Int) throws -> Data
  }

  /// What opening the app's own storage gives.
  struct Contents {
    let receipts: ReceiptStore
    let stores: StoreList
    let kitchen: KitchenCopy
    /// False for samples, which must never touch the real connection.
    var usesVault = true
    /// Shows the introduction, which otherwise only a phone with nothing on it gets.
    var isFirstRun = false
    /// A sample's connection, which is never kept.
    var connection: Connection?
  }

  struct SaveProblem {
    let reason: SaveError
    let scan: Scan
  }

  private(set) var phase = Phase.opening
  private(set) var shelf = Shelf()
  private(set) var recovery = Recovery()
  private(set) var isSaving = false
  var problem: SaveProblem?
  /// The receipt just scanned, for the screen that names it.
  var justScanned: Receipt?
  /// The receipt opened from the list.
  var opened: Receipt?
  let sync = SyncModel()
  let recipes = RecipesModel()
  var isIntroducing = false
  /// Opens the scanner, as its button does.
  var wantsScan = false
  private(set) var cameraGrant = Grant.notAsked
  private(set) var locationGrant = Grant.notAsked
  private(set) var badgeGrant = Grant.unknown
  private var hasDeclinedCount = false
  /// The household's stores, and this phone's new ones, so that a second visit finds them.
  var stores: [Store] { known + newStores.compactMap(Store.init) }
  private var known: [Store] = []
  private var newStores: [NewStore] = []
  /// Around the last scan. Held only until the next one, and never saved.
  private(set) var nearby = Nearby()
  /// Where the last scan was made, and when. Saved only if its store is said to be new.
  private var place: (fix: Fix, moment: Date)?

  private let open: () async throws -> Contents
  private let location = LocationFinder()
  /// A fix is judged against this, since a long receipt can take minutes to scan.
  private var scanBegan = Date.distantPast
  private var store: ReceiptStore?
  /// Shared by all who ask, since two at once would each settle the same interrupted saves.
  private var starting: Task<Void, Never>?

  init(open: @escaping () async throws -> Contents) {
    self.open = open
    // A receipt being named, or not yet offered for naming, isn't sent under the wrong store.
    sync.isHeld = { [weak self] id in
      guard let self else { return true }
      return isSaving || id == justScanned?.id || id == opened?.id
    }
    sync.onChange = { [weak self] in await self?.refresh() }
    sync.onStores = { [weak self] in self?.known = $0 }
    sync.onKitchen = { [recipes] in await recipes.load() }
  }

  func start() async {
    guard store == nil else { return }
    let task = starting ?? Task { await openStorage() }
    starting = task
    await task.value
    starting = nil
  }

  private func openStorage() async {
    phase = .opening
    do {
      let contents = try await open()
      let store = contents.receipts
      recovery = try await store.recover()
      await clearOld(in: store)
      shelf = try await store.contents()
      // Stores only help to name a receipt, so a list that can't be read never stops the app.
      known = (try? contents.stores.read()) ?? []
      try? await store.forgetUnusedNewStores()
      newStores = (try? await store.newStores()) ?? []
      try sync.open(
        receipts: store, stores: contents.stores, kitchen: contents.kitchen,
        usesVault: contents.usesVault, sample: contents.connection)
      recipes.open(contents.kitchen)
      self.store = store  // only once read, so that "Try again" starts over
      // Before anything that waits for iOS, so the empty list doesn't show first.
      let isNew = shelf == Shelf() && recovery == Recovery() && sync.connection == nil
      let hasSeenIt = !contents.usesVault || UserDefaults.standard.bool(forKey: Self.introduced)
      isIntroducing = contents.isFirstRun || isNew && !hasSeenIt
      hasDeclinedCount =
        contents.usesVault && UserDefaults.standard.bool(forKey: Self.declinedCount)
      phase = .open
      await Badge.show(shelf.unsentCount)
      await checkGrants()
    } catch {
      phase = .unreadable
    }
  }

  // MARK: Introducing and asking

  private static let introduced = "hasSeenIntroduction"
  private static let declinedCount = "hasDeclinedCount"

  /// Finished or left, it doesn't come back by itself.
  func introduced() {
    isIntroducing = false
    UserDefaults.standard.set(true, forKey: Self.introduced)
  }

  /// Without stores to compare with, where the phone is says nothing.
  var canOfferSuggestions: Bool { !stores.isEmpty && locationGrant == .notAsked }

  /// Asks iOS for the location, and looks around for the receipt being named.
  func suggestStores() async {
    let fix = await location.ask()
    locationGrant = location.grant
    if let fix, justScanned != nil {
      place = (fix, .now)
      nearby = StoreFinder.look(around: fix, at: .now, in: stores)
    }
  }

  /// A store the household doesn't have, met where the receipt was just scanned. Asks iOS
  /// for the location if it never has. An older receipt is opened anywhere, so where the
  /// phone is then says nothing. Nothing is kept until the receipt is saved.
  func makeNewStore(for receipt: Receipt) async -> NewStore {
    let isHere = receipt.id == justScanned?.id
    if isHere, locationGrant == .notAsked { await suggestStores() }
    return NewStore(
      fix: isHere ? place?.fix : nil, at: place?.moment ?? .now, day: receipt.day)
  }

  /// The first receipt has arrived, so there is something the count would have said.
  var canOfferCount: Bool {
    badgeGrant == .notAsked && !hasDeclinedCount
      && shelf.receipts.contains { $0.state == .onServer }
  }

  func showCount() async {
    await Badge.ask()
    await Badge.show(shelf.unsentCount)
    await checkGrants()
  }

  func declineCount() {
    hasDeclinedCount = true
    UserDefaults.standard.set(true, forKey: Self.declinedCount)
  }

  /// They can be changed in the Settings app at any time.
  func checkGrants() async {
    cameraGrant = .camera
    locationGrant = location.grant
    badgeGrant = await Badge.permission()
  }

  /// When the server was last reached, if that is longer ago than being out explains. Only
  /// on Wi-Fi: the app can't know that it is at home, and on mobile data it surely isn't.
  var overdueSince: Date? {
    guard sync.trouble == .unreachable,
      sync.absence == .noAnswer || sync.absence == .nameNotFound
    else { return nil }
    return shelf.overdue(lastReached: sync.reachedAt, at: .now)
  }

  // MARK: Coming and going

  func appOpened() async {
    await start()
    await sync.sync()
  }

  /// Back in front, perhaps after the phone was locked, when nothing here could be read.
  func appReturned() async {
    sync.appReturned()
    guard phase != .opening else { return }  // `appOpened` is on its way
    await checkGrants()
    if let store {
      await clearOld(in: store)
      await refresh()
    } else if !isSaving {
      await start()
    }
    await sync.sync()
  }

  func appLeft() {
    sync.appLeft()
    requestRefresh()
  }

  /// A visit from iOS. Scans can't be read while the phone is locked, so then it only asks
  /// for another.
  func refreshInBackground() async {
    guard UIApplication.shared.isProtectedDataAvailable else {
      return BackgroundRefresh.request(true)
    }
    await start()
    await sync.sync()
    requestRefresh()
  }

  private func requestRefresh() {
    // Storage that couldn't be read may hold something to send.
    let isWaiting = store == nil || shelf.receipts.contains { $0.state == .waiting }
    BackgroundRefresh.request(isWaiting && (store == nil || sync.connection != nil))
  }

  /// What the server has had for 30 days goes from the phone (R4).
  private func clearOld(in store: ReceiptStore) async {
    let moment = Date.now.addingTimeInterval(-30 * 24 * 3600)
    try? await store.clearSent(before: moment, except: opened?.id)
  }

  /// The person has read what an interrupted save came to.
  func acknowledgeRecovery() async {
    for id in recovery.incomplete { try? await store?.discardIncomplete(id) }
    recovery = Recovery()
  }

  /// The scanner is opening. Even with no stores to compare with, this may be a new one.
  func scanStarts() {
    nearby = Nearby()
    place = nil
    scanBegan = .now
    location.start()
  }

  /// The scanner closed without a scan.
  func scanEnds() {
    _ = location.finish()
  }

  /// Saves a scan at once, before it is named, so that closing the app loses nothing.
  func keep(_ scan: Scan) async {
    guard let store, !isSaving else { return }
    isSaving = true
    defer { isSaving = false }
    // Before saving, which can take a while. A second try finds what the first worked out.
    if let fix = location.finish() {
      place = (fix, scanBegan)
      nearby = StoreFinder.look(around: fix, at: scanBegan, in: stores)
    }
    do {
      var receipt = try await store.save(
        pageCount: scan.pageCount, scannedAt: scan.scannedAt, timeZone: .current, store: nil,
        page: { try await scan.page($0) })
      if let suggested = nearby.suggested,
        let named = try? await store.refile(
          receipt.id, day: receipt.day, store: suggested.choice(.nearby))
      {
        receipt = named
      }
      await refresh()
      justScanned = receipt
    } catch {
      problem = SaveProblem(reason: error, scan: scan)
    }
  }

  /// Files a receipt under a date and store, `new` being one made for it. False when it
  /// could not be written.
  func refile(
    _ receipt: Receipt, day: String, store choice: StoreChoice?, new: NewStore? = nil
  ) async -> Bool {
    guard let store else { return false }
    guard day != receipt.day || choice != receipt.store else { return true }
    guard (try? await store.refile(receipt.id, day: day, store: choice, new: new)) != nil else {
      return false
    }
    await refresh()
    return true
  }

  /// Lets a refused receipt be sent again.
  func tryAgain(_ receipt: Receipt) async {
    try? await store?.markRefused(receipt.id, nil)
    await refresh()
  }

  /// A receipt as it is now, which sending may have changed since it was opened.
  func current(_ receipt: Receipt) -> Receipt {
    shelf.receipts.first { $0.id == receipt.id } ?? receipt
  }

  /// False when the files are still there.
  func delete(_ receipt: Receipt) async -> Bool {
    guard let store, (try? await store.delete(receipt.id)) != nil else { return false }
    await refresh()
    return true
  }

  func preview(of receipt: Receipt) async -> [CGImage] {
    guard let data = await store?.image(of: receipt) else { return [] }
    return await Task.detached { ReceiptPreview.make(from: data) }.value
  }

  private func refresh() async {
    guard let store else { return }
    do {
      shelf = try await store.contents()
      newStores = try await store.newStores()
      await Badge.show(shelf.unsentCount)
    } catch {
      // Behind a locked phone this is expected: `appReturned` reads it all again.
      let app = UIApplication.shared
      guard app.isProtectedDataAvailable, app.applicationState != .background else { return }
      self.store = nil
      phase = .unreadable
    }
  }
}
