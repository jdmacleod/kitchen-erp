import Foundation
import Testing

@testable import CaptureKit

@Suite struct RecipeTests {
  private let root = FileManager.default.temporaryDirectory.appending(path: UUID().uuidString)

  private func book(_ recipes: [String], ingredients: [String] = []) throws -> RecipeBook {
    let copy = KitchenCopy(root: root)
    defer { try? FileManager.default.removeItem(at: root) }
    func items(_ all: [String]) -> Data {
      Data(#"{"items":[\#(all.joined(separator: ","))]}"#.utf8)
    }
    try copy.replace(.recipes, with: items(recipes), tag: nil)
    try copy.replace(.ingredients, with: items(ingredients), tag: nil)
    try copy.markChecked(at: .now)
    return try #require(try copy.read())
  }

  private func sample() throws -> RecipeBook {
    try book([Written.noodlesJSON, Written.syrupJSON], ingredients: [Written.onionJSON])
  }

  /// 6E.10: the web's own cases (`cook-recipe-display.test.tsx`), and a few more.
  @Test(arguments: [
    ("0.3333333333333333333333333333", "1/3"), ("1.666666666666666666666666667", "1 2/3"),
    ("0.1666666666666666666666666667", "1/6"), ("0.25", "0.25"), ("1.5000", "1.5"),
    ("3", "3"), ("0.142857142857", "0.143"), ("0.00025", "0.00025"), ("1–2", "1–2"),
    ("0.3333333333333333333333333333–0.5", "1/3–0.5"), ("a handful", "a handful"),
    ("1200", "1200"), ("10.00", "10"),
  ])
  func amountsReadAsOnTheWeb(written: String, read: String) {
    #expect(Amount.words(written) == read)
  }

  @Test func aRecipeIsReadWhole() throws {
    let noodles = try #require(try sample()[Written.noodles])
    #expect(noodles.serves == "2" && noodles.time == "18 min")
    #expect(noodles.folder == "mains/noodles")
    #expect(noodles.page?.host() == "recipes.example")
    #expect(noodles.lines.map(\.amount) == ["200 g", "1–1.5 cups", "1/3 cup", "a pinch"])
    #expect(noodles.lines[2].refRecipeId == Written.syrup)
    let body = try #require(noodles.body)
    // A note stands between the steps and takes no number.
    #expect(body[0].numbered.map(\.number) == [1, nil, 2])
    #expect(body[0].steps[0][3] == .timer(name: nil, amount: "8 minutes"))
    #expect(body[0].steps[2][1] == .cookware("colander"))
    #expect(
      body[1].steps[0] == [
        .ingredient(name: "the syrup", amount: "1/3 cup", note: nil, recipe: Written.syrup),
        .text(" and glitter"),  // a kind only a newer server knows
      ])
  }

  @Test func onlyAWebAddressIsOffered() throws {
    let syrup = try #require(try sample()[Written.syrup])
    #expect(syrup.page == nil)
    #expect(syrup.serves == "a jar" && syrup.makesWords == "500 ml")
  }

  @Test(arguments: [
    ("noodles", 1), ("glow nood", 1), ("creme", 1), ("SPRING ONION", 1), ("scallion", 1),
    ("rice noodles", 1), ("dinner", 1), ("oodles", 0), ("noodles plum", 1), ("", 2),
  ])
  func searchLooksAtTitlesIngredientsAndTags(text: String, count: Int) throws {
    #expect(try sample().search(text).count == count)
  }

  @Test func titlesComeFirstThenTheRestByName() throws {
    let book = try book([
      Written.plain("Zesty plum tart", path: "z.cook"),
      Written.plain("Apple cake", path: "a.cook", tags: #""plum season""#),
      Written.plain("Plum jam", path: "private/jam.cook"),
    ])
    #expect(book.search("plum").map(\.title) == ["Plum jam", "Zesty plum tart", "Apple cake"])
  }

  @Test func foldersHoldWhatIsBelowThem() throws {
    let book = try book([
      Written.noodlesJSON, Written.syrupJSON,
      Written.plain("Old stew", path: "mains-old/stew.cook"),
      Written.plain("Toast", path: "toast.cook"),
    ])
    #expect(book.folders == ["basics", "mains", "mains/noodles", "mains-old"])
    #expect(book.search("", in: "mains").map(\.title) == ["Glowworm Noodles"])
    #expect(book.search("", tagged: "dinner").map(\.title) == ["Glowworm Noodles"])
    #expect(book.tags == ["dinner"])
  }
}

@Suite final class KitchenCopyTests {
  private let root = FileManager.default.temporaryDirectory.appending(path: UUID().uuidString)
  private let server = FakeServer()
  private let receipts: ReceiptStore
  private let copy: KitchenCopy

  init() throws {
    receipts = try ReceiptStore(root: root, files: DiskFiles(), join: { $0[0] })
    copy = KitchenCopy(root: root)
  }

  deinit { try? FileManager.default.removeItem(at: root) }

  @discardableResult
  private func sync() async throws -> SyncReport {
    try await Sync(
      Connection(code: code("http://kitchen.local:8080")), receipts: receipts,
      storeList: StoreList(root: root), kitchen: copy
    ) { [server] in try await server.answer($0, $1) }
    .run(claim: { _ in true }, progress: {})
  }

  private func scan() async throws {
    _ = try await receipts.save(
      pages: [Data("receipt".utf8)], scannedAt: .now, timeZone: .gmt, store: nil)
  }

  private func fill() async throws {
    await server.setKitchen(recipes: Written.noodlesJSON, ingredients: Written.onionJSON)
    #expect(try await sync().kitchen == .allowed)
  }

  /// 6E.1: read back by a new `KitchenCopy`, as after a restart with no network.
  @Test func theCopyOutlivesTheApp() async throws {
    #expect(try copy.read() == nil && copy.checkedAt == nil)
    try await fill()
    await server.set(away: true)
    try await sync()
    let book = try #require(try KitchenCopy(root: root).read())
    #expect(book.recipes.map(\.title) == ["Glowworm Noodles"])
    #expect(book.ingredients.map(\.name) == ["scallion"])
    let folder = root.appending(path: "kitchen")
    #expect(
      try folder.resourceValues(forKeys: [.isExcludedFromBackupKey]).isExcludedFromBackup == true)
  }

  /// 6E.6
  @Test func onlyWhatChangedIsSentAgain() async throws {
    try await fill()
    let first = try #require(copy.checkedAt)
    try await sync()
    #expect(await server.answered == ["recipes", "ingredients"])
    #expect(try #require(copy.checkedAt) > first)
    await server.setKitchen(recipes: Written.syrupJSON, ingredients: Written.onionJSON)
    try await sync()
    #expect(await server.answered == ["recipes", "ingredients", "recipes"])
    #expect(try copy.read()?.recipes.map(\.id) == [Written.syrup])
  }

  @Test func aFileThatIsGoneIsFetchedAgain() async throws {
    try await fill()
    try FileManager.default.removeItem(at: root.appending(path: "kitchen/recipes.json"))
    try await sync()
    #expect(try copy.read()?.recipes.count == 1)
  }

  /// 6E.7: a phone that may only send receipts goes on doing so.
  @Test(arguments: [(403, KitchenAccess.notAllowed), (404, .notOffered)])
  func receiptsGoWithoutTheKitchen(status: Int, access: KitchenAccess) async throws {
    await server.setKitchen(status: status)
    try await scan()
    let report = try await sync()
    #expect(report.sent == 1 && report.trouble == nil && report.kitchen == access)
    #expect(try copy.read() == nil)
  }

  @Test func leaveTakenBackTakesTheRecipesToo() async throws {
    try await fill()
    await server.setKitchen(status: 403)
    #expect(try await sync().kitchen == .notAllowed)
    #expect(!FileManager.default.fileExists(atPath: root.appending(path: "kitchen").path))
  }

  /// 6E.8, both ways the server says it: at the greeting, and when asked for something.
  @Test(arguments: [true, false])
  func aRevokedPhoneKeepsItsReceiptsAndNoRecipes(atGreeting: Bool) async throws {
    try await fill()
    try await scan()
    if atGreeting { await server.set(stranger: true) } else { await server.plan(.revoked) }
    #expect(try await sync().trouble == (atGreeting ? .unknownPhone : .refusedToken))
    #expect(!FileManager.default.fileExists(atPath: root.appending(path: "kitchen").path))
    #expect(try await receipts.contents().receipts.map(\.state) == [.waiting])
  }

  @Test func beingOutOrMeetingAWebPageTakesNothing() async throws {
    try await fill()
    await server.set(away: true)
    try await sync()
    await server.set(webPage: true)
    try await sync()
    #expect(try copy.read()?.recipes.count == 1)
  }

  /// A server in trouble, or one saying something this app can't read, is no reason to lose
  /// the last copy, nor to call the receipts' sending a failure.
  @Test func aBadAnswerLeavesTheLastCopy() async throws {
    try await fill()
    await server.setKitchen(status: 503)
    var report = try await sync()
    #expect(report.trouble == nil && report.kitchen == nil)
    await server.setKitchen(recipes: #"{"id":1}"#)
    report = try await sync()
    #expect(report.trouble == nil && report.kitchen == nil)
    #expect(try copy.read()?.recipes.map(\.id) == [Written.noodles])
  }
}
