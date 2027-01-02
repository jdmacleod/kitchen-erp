import Foundation
import Testing

@testable import CaptureKit

private let now = Date(timeIntervalSince1970: 1_798_000_000)

private func fix(north metres: Double = 0, accuracy: Double = 10, age: TimeInterval = 5) -> Fix {
  Fix(
    latitude: metres / 110_574, longitude: -30, accuracy: accuracy,
    takenAt: now.addingTimeInterval(-age))
}

/// Stores the household doesn't have yet (docs/spec/19, 6D), from the tap to the decision.
@Suite final class NewStoreTests {
  private let root = FileManager.default.temporaryDirectory.appending(path: UUID().uuidString)
  private let server = FakeServer()
  private let receipts: ReceiptStore
  private let real = UUID()

  init() throws {
    receipts = try ReceiptStore(root: root, files: DiskFiles(), join: { $0[0] })
  }

  deinit { try? FileManager.default.removeItem(at: root) }

  /// A receipt scanned and filed under `store`, as the save screen does it.
  private func scan(_ number: Int, _ store: NewStore, isMade: Bool = true) async throws -> Receipt {
    let receipt = try await receipts.save(
      pages: [Data("receipt \(number)".utf8)], scannedAt: now, timeZone: .gmt, store: nil)
    return try await receipts.refile(
      receipt.id, day: receipt.day, store: store.choice, new: isMade ? store : nil)
  }

  @discardableResult
  private func sync() async throws -> SyncReport {
    try await Sync(
      Connection(code: code("http://kitchen.local:8080")), receipts: receipts,
      storeList: StoreList(root: root)
    ) { [server] in try await server.answer($0, $1) }.run(claim: { _ in true }, progress: {})
  }

  private func listReal() async {
    await server.setList(
      items: """
        {"id":"\(real.uuidString.lowercased())","vendor_name":"Quillfish Grocer",
         "location_name":"Saltmarsh","lat":"0.0001","lon":"-30","parent_location_id":null}
        """)
  }

  private func new(_ name: String? = nil, fix: Fix? = fix()) -> NewStore {
    var store = NewStore(fix: fix, at: now, day: "2026-12-23")
    if let name { store.call(name) }
    return store
  }

  /// 6D.1
  @Test func aTapIsEnoughAndNothingNeedsTyping() async throws {
    let store = new()
    let receipt = try await scan(1, store)
    #expect(receipt.name == "2026-12-23-new-store")
    #expect(try await receipts.newStores() == [store])
    #expect(receipt.store?.location == "2026-12-23")
  }

  @Test func itsPlaceAndNameAreSentWithTheReceipt() async throws {
    let store = new("  Quillfish\n Grocer ")
    _ = try await scan(1, store)
    #expect(try await sync().sent == 1)
    let form = try #require(await server.forms.first)
    for (field, value) in [
      ("new_store_id", store.id.uuidString.lowercased()), ("new_store_name", "Quillfish Grocer"),
      ("lat", "0.000000"), ("lon", "-30.000000"), ("accuracy_m", "10"),
    ] {
      #expect(form.contains("name=\"\(field)\"\r\n\r\n\(value)\r\n"), "\(field)")
    }
    #expect(!form.contains("\"store_id\"") && !form.contains("store_source"))
    #expect(try await receipts.contents().receipts.first?.isStoreDropped == false)
  }

  /// A known store's receipt still says nothing of where the phone was.
  @Test func onlyANewStoresPlaceIsEverSent() async throws {
    let receipt = try await scan(1, new())
    let known = StoreChoice(id: real, name: "Larkspur Market", source: .person)
    _ = try await receipts.refile(receipt.id, day: receipt.day, store: known)
    try await sync()
    let form = try #require(await server.forms.first)
    #expect(!form.contains("\"lat\"") && !form.contains("new_store"))
  }

  /// 6D.10: too rough or too old to put a pin by.
  @Test(arguments: [nil, fix(accuracy: 201), fix(accuracy: -1), fix(age: 121)])
  func withoutAUsableFixItStillWorks(fix: Fix?) async throws {
    let store = new(fix: fix)
    #expect(store.place == nil)
    _ = try await scan(1, store)
    #expect(try await sync().sent == 1)
    let form = try #require(await server.forms.first)
    #expect(form.contains("new_store_id"))
    #expect(!form.contains("\"lat\"") && !form.contains("accuracy"))
  }

  /// 6D.3's phone half: a second visit is the same new store.
  @Test func aSecondVisitSuggestsIt() async throws {
    let store = new()
    _ = try await scan(1, store)
    let places = try await receipts.newStores().compactMap(Store.init)
    let found = StoreFinder.look(around: fix(north: 60), at: now, in: places)
    let choice = try #require(found.suggested).choice(.nearby)
    #expect(choice.newStore == store.id && choice.id == nil)
    #expect(choice.isSamePlace(as: store.choice) && !choice.isSamePlace(as: new().choice))
    let second = try await receipts.save(
      pages: [Data("receipt 2".utf8)], scannedAt: now, timeZone: .gmt, store: choice)
    #expect(second.name == "2026-12-23-new-store-2")
    #expect(try await sync().sent == 2)
    let ids = await server.forms.compactMap {
      $0.firstMatch(of: /new_store_id"\r\n\r\n([^\r]*)/)?.1
    }
    #expect(Set(ids).count == 1 && ids.count == 2)
    #expect(await server.forms.allSatisfy { $0.contains("\"lat\"") })
  }

  @Test func aLostAnswerIsTriedAgainWithTheSameFields() async throws {
    _ = try await scan(1, new())
    await server.plan(.answerLost)
    try await sync()
    try await sync()
    let (keys, forms) = (await server.keys, await server.forms)
    #expect(keys.count == 2 && keys[0] == keys[1] && forms[0] == forms[1])
    #expect(await server.documents.count == 1)
  }

  /// 6D.14: the phone's own entry becomes the real store, on sent and unsent receipts.
  @Test(arguments: ["accepted", "matched"])
  func aDecidedStoreTakesItsPlace(outcome: String) async throws {
    let store = new()
    _ = try await scan(1, store)
    try await sync()
    _ = try await scan(2, store, isMade: false)
    await listReal()
    await server.decide(store.id, outcome, real)
    #expect(try await sync().sent == 1)
    let kept = try await receipts.contents().receipts
    #expect(kept.map(\.store?.id) == [real, real] && kept.allSatisfy { $0.store?.newStore == nil })
    #expect(
      Set(kept.map(\.name)) == ["2026-12-23-quillfish-grocer", "2026-12-23-quillfish-grocer-2"])
    #expect(try await receipts.newStores().isEmpty)
    let last = try #require(await server.forms.last)
    #expect(last.contains("\"store_id\"") && !last.contains("new_store"))
  }

  /// 6D.15, and a store closed since counts as none.
  @Test(arguments: [("dismissed", false), ("accepted", true)])
  func notAStoreIsForgotten(outcome: String, isNamed: Bool) async throws {
    let store = new()
    _ = try await scan(1, store)
    try await sync()
    _ = try await scan(2, store, isMade: false)
    await server.decide(store.id, outcome, isNamed ? UUID() : nil)
    try await sync()
    let kept = try await receipts.contents().receipts
    #expect(kept.allSatisfy { $0.store == nil && $0.name.contains("unknown-store") })
    #expect(try await receipts.newStores().isEmpty)
    #expect(try #require(await server.forms.last).contains("store_id") == false)
  }

  /// Saved from a screen that was open while the decision arrived.
  @Test func aReceiptFiledUnderTheOldIdAfterwardsIsPutRight() async throws {
    let store = new()
    _ = try await scan(1, store)
    try await sync()
    await listReal()
    await server.decide(store.id, "accepted", real)
    try await sync()
    _ = try await scan(2, store, isMade: false)
    try await sync()
    #expect(try await receipts.contents().receipts.map(\.store?.id) == [real, real])
  }

  @Test func oneNeverUsedIsForgottenAndOneTheServerHasIsNot() async throws {
    let (sent, unused) = (new("Gullwing Books"), new())
    let first = try await scan(1, sent)
    let second = try await scan(2, unused)
    _ = try await receipts.refile(second.id, day: second.day, store: nil)
    try await sync()
    try await receipts.delete(first.id)
    try await receipts.forgetUnusedNewStores()
    #expect(try await receipts.newStores().map(\.id) == [sent.id])
  }

  @Test func anOlderServerWithoutDecisionsIsFine() async throws {
    _ = try await scan(1, new())
    await listReal()
    let report = try await sync()
    #expect(report.trouble == nil && report.sent == 1)
    #expect(try await receipts.newStores().count == 1)
  }

  @Test func aDamagedListCostsNoReceipt() async throws {
    _ = try await scan(1, new())
    try Data("not json".utf8).write(to: root.appending(path: "new-stores.json"))
    #expect(try await sync().sent == 1)
    #expect(try #require(await server.forms.first).contains("new_store_id"))
  }

  /// A receipt kept by an earlier version has no such field.
  @Test func anEarlierRecordStillReads() throws {
    let old = Data(#"{"name":"Larkspur Market","source":"person"}"#.utf8)
    #expect(try JSONDecoder().decode(StoreChoice.self, from: old).newStore == nil)
  }
}
