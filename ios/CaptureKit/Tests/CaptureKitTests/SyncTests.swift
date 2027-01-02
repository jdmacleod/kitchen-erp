import CryptoKit
import Foundation
import Testing

@testable import CaptureKit

/// A stand-in for the household's server. It matches receipts by their bytes, as the real
/// one does, and can be told to misbehave.
actor FakeServer {
  enum Mishap { case answerLost, unwell, tooLarge, revoked }

  private(set) var paths: [String] = []
  /// Parts of the kitchen sent whole, rather than as unchanged.
  private(set) var answered: [String] = []
  private(set) var documents: [Data: UUID] = [:]
  private(set) var forms: [String] = []
  private var stores: [UUID: String] = [:]
  private(set) var keys: [String] = []
  private(set) var wasGivenToken = false
  private(set) var strangerWasGivenToken = false
  private var mishaps: [Mishap] = []
  /// Another household's Kitchen ERP, or this one after the phone's access was removed.
  var isStranger = false
  /// Another device altogether, such as a router with its own web page.
  var isWebPage = false
  var isAway = false
  /// Hosts the server answers at. Nil for every one.
  var home: String?
  /// Another device has this one, such as a router with its own web page.
  var strangersHost: String?
  /// What the store list is answered with.
  var listStatus = 200
  var listItems = ""
  var listDecided: String?
  var helloStatus: Int?
  /// What the recipes and ingredients are answered with. Older servers have neither.
  private var kitchen: (status: Int, recipes: String, ingredients: String) = (404, "", "")

  func plan(_ next: Mishap...) { mishaps = next }
  func live(at home: String?, stranger: String? = nil) {
    (self.home, strangersHost) = (home, stranger)
  }
  func setList(status: Int = 200, items: String = "") { (listStatus, listItems) = (status, items) }
  /// As `GET /capture/stores` tells it: the phone's id, the outcome and the real store.
  func decide(_ newStore: UUID, _ outcome: String, _ store: UUID? = nil) {
    let named = store.map { "\"\($0.uuidString.lowercased())\"" } ?? "null"
    listDecided = #"""
      {"new_store_id":"\#(newStore.uuidString.lowercased())","outcome":"\#(outcome)",
       "vendor_location_id":\#(named)}
      """#
  }
  func setKitchen(status: Int = 200, recipes: String = "", ingredients: String = "") {
    kitchen = (status, recipes, ingredients)
  }
  func setHello(status: Int) { helloStatus = status }
  func set(stranger: Bool = false, away: Bool = false, webPage: Bool = false) {
    (isStranger, isAway, isWebPage) = (stranger, away, webPage)
  }

  func answer(_ request: URLRequest, _ body: Data?) throws -> (Data, HTTPURLResponse) {
    let url = try #require(request.url)
    let isOther = url.host() == strangersHost
    if isAway || !(home == nil || url.host() == home || isOther) {
      throw URLError(.cannotConnectToHost)
    }
    paths.append(url.lastPathComponent)
    if request.value(forHTTPHeaderField: "Authorization") == "Bearer kerp_invented" {
      if isOther { strangerWasGivenToken = true }
      wasGivenToken = true
    }
    func reply(
      _ status: Int, _ text: String, tag: String? = nil
    ) throws -> (Data, HTTPURLResponse) {
      let response = HTTPURLResponse(
        url: url, statusCode: status, httpVersion: nil, headerFields: tag.map { ["ETag": $0] })
      return (Data(text.utf8), try #require(response))
    }
    switch url.path() {
    case _ where isWebPage || isOther: return try reply(200, "<html>Sign in</html>")
    case "/api/v1/capture/hello":
      if let helloStatus { return try reply(helloStatus, "{}") }
      let sent = try #require(body)
      let hello = try #require(JSONSerialization.jsonObject(with: sent) as? [String: String])
      let nonce = try #require(hello["nonce"])
      let key = SHA256.hash(data: Data((isStranger ? "another" : "kerp_invented").utf8))
        .hex
      let proof = HMAC<SHA256>.authenticationCode(
        for: Data(nonce.utf8), using: SymmetricKey(data: Data(key.utf8)))
      return try reply(200, #"{"proof":"\#(proof.hex)"}"#)
    case "/api/v1/capture/stores":
      let known = #"["http://192.168.1.33:8080","http://kitchen.local:8080","http://8.8.8.8"]"#
      let decided = listDecided.map { #","decided":[\#($0)]"# } ?? ""
      return try reply(listStatus, #"{"items":[\#(listItems)],"addresses":\#(known)\#(decided)}"#)
    case "/api/v1/receipts":
      return try receive(request, try #require(body)) { try reply($0, $1) }
    case "/api/v1/phone/recipes", "/api/v1/phone/ingredients":
      guard kitchen.status == 200 else { return try reply(kitchen.status, "{}") }
      let items = url.lastPathComponent == "recipes" ? kitchen.recipes : kitchen.ingredients
      let tag = "\"\(SHA256.hash(data: Data(items.utf8)).hex)\""
      if request.value(forHTTPHeaderField: "If-None-Match") == tag { return try reply(304, "") }
      answered.append(url.lastPathComponent)
      return try reply(200, #"{"items":[\#(items)]}"#, tag: tag)
    default: return try reply(404, "{}")
    }
  }

  private func receive(
    _ request: URLRequest, _ body: Data, _ reply: (Int, String) throws -> (Data, HTTPURLResponse)
  ) throws -> (Data, HTTPURLResponse) {
    let mishap = mishaps.isEmpty ? nil : mishaps.removeFirst()
    switch mishap {
    case .unwell: return try reply(503, "{}")
    case .tooLarge: return try reply(413, "{}")
    case .revoked: return try reply(401, "{}")
    case .answerLost, nil: break
    }
    let parts = body.split(separator: Data("Content-Type: image/jpeg\r\n\r\n".utf8))
    forms.append(String(decoding: parts[0], as: UTF8.self))
    keys.append(try #require(request.value(forHTTPHeaderField: "Idempotency-Key")))
    let isNew = documents[parts[1]] == nil
    let id = documents[parts[1]] ?? UUID()
    // As the server does: a receipt it has already keeps the store it came with.
    let store = forms.last?.firstMatch(of: /"(new_)?store_id"\r\n\r\n([^\r]*)/).map {
      String($0.2)
    }
    if isNew { stores[id] = store }
    let hint = store.map { stores[id] == $0 ? #""kept""# : #""dropped""# } ?? "null"
    documents[parts[1]] = id
    if mishap == .answerLost { throw URLError(.networkConnectionLost) }
    let document = #"{"id":"\#(id.uuidString.lowercased())"}"#
    return try reply(isNew ? 201 : 200, #"{"document":\#(document),"store_hint":\#(hint)}"#)
  }
}

@Suite final class SyncTests {
  private let root = FileManager.default.temporaryDirectory.appending(path: UUID().uuidString)
  private let server = FakeServer()
  private let receipts: ReceiptStore

  init() throws {
    receipts = try ReceiptStore(root: root, files: DiskFiles(), join: { $0[0] })
  }

  deinit { try? FileManager.default.removeItem(at: root) }

  @discardableResult
  private func scan(_ number: Int, store: StoreChoice? = nil) async throws -> Receipt {
    try await receipts.save(
      pages: [Data("receipt \(number)".utf8)],
      scannedAt: Date(timeIntervalSince1970: 1_798_000_000 + Double(number) * 60),
      timeZone: .gmt, store: store)
  }

  private func round(_ connection: Connection? = nil) throws -> Sync {
    Sync(
      try connection ?? Connection(code: code("http://kitchen.local:8080")),
      receipts: receipts, storeList: StoreList(root: root)
    ) { [server] in try await server.answer($0, $1) }
  }

  @discardableResult
  private func sync(
    holding held: UUID? = nil, progress: @escaping @Sendable () async -> Void = {}
  ) async throws -> SyncReport {
    try await round().run(claim: { $0 != held }, progress: progress)
  }

  private func states() async throws -> [Receipt.State] {
    try await receipts.contents().receipts.reversed().map(\.state)
  }

  /// 6C.1
  @Test func tenReceiptsArriveOnceEachOldestFirst() async throws {
    let store = StoreChoice(id: UUID(), name: "Larkspur Market", source: .nearby)
    for number in 1...10 { try await scan(number, store: store) }
    let report = try await sync()
    #expect(report.sent == 10 && report.trouble == nil && report.stores == [])
    #expect(try await sync().sent == 0)
    let forms = await server.forms
    #expect(await server.documents.count == 10 && forms.count == 10)
    #expect(forms == forms.sorted { Self.time(in: $0) < Self.time(in: $1) })
    #expect(forms[0].contains("name=\"captured_at\"\r\n\r\n2026-12-23T"))
    let id = try #require(store.id?.uuidString.lowercased())
    #expect(forms[0].contains("name=\"store_id\"\r\n\r\n\(id)\r\n"))
    #expect(forms[0].contains("name=\"store_source\"\r\n\r\nnearby\r\n"))
    // The label stays on the phone.
    #expect(!forms.joined().contains("larkspur"))
    #expect(try await states().allSatisfy { $0 == .onServer })
  }

  private static func time(in form: String) -> Substring {
    form.split(separator: "\r\n\r\n")[1].prefix(20)
  }

  /// 6C.2, and a store changed between the two tries.
  @Test func aLostAnswerMakesNoSecondDocument() async throws {
    let receipt = try await scan(1)
    await server.plan(.answerLost)
    #expect(try await sync().trouble == .unreachable)
    #expect(try await states() == [.waiting])
    let store = StoreChoice(id: UUID(), name: "Larkspur Market", source: .person)
    _ = try await receipts.refile(receipt.id, day: receipt.day, store: store)
    #expect(try await sync().sent == 1)
    #expect(await server.documents.count == 1)
    // The server refuses a key used again with other fields.
    #expect(Set(await server.keys).count == 2)
    // It came without a store the first time, and the server keeps it so.
    #expect(try await receipts.contents().receipts.first?.isStoreDropped == true)
  }

  @Test func aStoreTheServerKeptIsNotCalledDropped() async throws {
    try await scan(1, store: StoreChoice(id: UUID(), name: "Larkspur Market", source: .person))
    try await scan(2)
    try await sync()
    #expect(try await receipts.contents().receipts.map(\.isStoreDropped) == [false, false])
  }

  @Test func anUnchangedRetryUsesTheSameKey() async throws {
    try await scan(1)
    await server.plan(.answerLost)
    try await sync()
    try await sync()
    let keys = await server.keys
    #expect(keys.count == 2 && keys[0] == keys[1])
  }

  /// 6C.4
  @Test(arguments: [(true, ServerTrouble.stranger), (false, .unknownPhone)])
  func aStrangerGetsNeitherTokenNorReceipt(isWebPage: Bool, trouble: ServerTrouble) async throws {
    try await scan(1)
    await server.set(stranger: true, webPage: isWebPage)
    #expect(try await sync().trouble == trouble)
    #expect(await server.paths == ["hello"])
    #expect(await server.wasGivenToken == false)
    #expect(try await states() == [.waiting])
  }

  /// 6C.5
  @Test func aRevokedTokenStopsAndKeepsEverything() async throws {
    for number in 1...3 { try await scan(number) }
    await server.plan(.revoked)
    #expect(try await sync().trouble == .refusedToken)
    #expect(await server.paths.filter { $0 == "receipts" }.count == 1)
    #expect(try await states() == [.waiting, .waiting, .waiting])
    #expect(try await sync().sent == 3)
  }

  /// Said even when there is nothing to send, which would otherwise be the first sign of it.
  @Test func aRevokedTokenShowsWithNothingWaiting() async throws {
    await server.setList(status: 401)
    #expect(try await sync().trouble == .refusedToken)
  }

  @Test func receiptsDoNotWaitForTheStoreList() async throws {
    try await scan(1)
    await server.setList(status: 503)
    let report = try await sync()
    #expect(report.sent == 1 && report.trouble == .unwell && report.stores == nil)
  }

  /// 6C.6
  @Test func oneRefusedReceiptDoesNotHoldUpTheOthers() async throws {
    let first = try await scan(1)
    for number in 2...4 { try await scan(number) }
    await server.plan(.tooLarge, .unwell)
    let report = try await sync()
    #expect(report.sent == 2 && report.refused == 1 && report.trouble == .unwell)
    #expect(
      try await states() == [.needsAttention(.tooLarge), .waiting, .onServer, .onServer])
    // Refused ones are left alone until the person asks.
    #expect(try await sync().sent == 1)
    try await receipts.markRefused(first.id, nil)
    #expect(try await sync().sent == 1)
  }

  @Test func awayFromHomeNothingChanges() async throws {
    try await scan(1)
    await server.set(away: true)
    #expect(try await sync().trouble == .unreachable)
    #expect(try await states() == [.waiting])
  }

  @Test func aReceiptBeingNamedWaits() async throws {
    let held = try await scan(1)
    try await scan(2)
    #expect(try await sync(holding: held.id).sent == 1)
    #expect(try await states() == [.waiting, .onServer])
  }

  @Test func whatTheServerHasKeepsItsStoreAndLosesItsPages() async throws {
    let store = StoreChoice(id: UUID(), name: "Larkspur Market", source: .person)
    let receipt = try await scan(1, store: store)
    try await sync()
    let moved = try await receipts.refile(receipt.id, day: "2026-11-02", store: nil)
    #expect(moved.store == store && moved.name == "2026-11-02-larkspur-market")
    #expect(await receipts.image(of: moved) != nil)
    let pages = root.appending(path: "receipts/\(receipt.id.uuidString)/pages")
    #expect(!FileManager.default.fileExists(atPath: pages.path))
  }

  /// Receipts kept by the first version of the app, before there was a server to send to.
  @Test func olderRecordsAreWaiting() async throws {
    let receipt = try await scan(1)
    let file = root.appending(path: "receipts/\(receipt.id.uuidString)/receipt.json")
    let text = try String(contentsOf: file, encoding: .utf8)
    #expect(!text.contains("document") && !text.contains("refusal"))
    #expect(receipt.state == .waiting)
  }

  /// 6C.8, R4
  @Test func onlyWhatTheServerHasHadForLongIsCleared() async throws {
    try await scan(1)
    try await sync()
    let held = try await scan(2)
    try await sync()
    try await scan(3)
    #expect(try await receipts.contents().unsentCount == 1)
    try await receipts.clearSent(before: .now.addingTimeInterval(-3600))
    #expect(try await receipts.contents().receipts.count == 3)
    try await receipts.clearSent(before: .distantFuture, except: held.id)
    #expect(try await states() == [.onServer, .waiting])
    try await receipts.clearSent(before: .distantFuture)
    #expect(try await states() == [.waiting])
  }

  /// 6C.3: leaving the app can end a round at any point.
  @Test func aRoundCutShortLosesNothing() async throws {
    for number in 1...3 { try await scan(number) }
    let sync = try round()
    let cut = Task {
      await sync.run(claim: { _ in true }, progress: { withUnsafeCurrentTask { $0?.cancel() } })
    }
    #expect(await cut.value.sent == 1)
    #expect(try await states() == [.onServer, .waiting, .waiting])
    #expect(try await self.sync().sent == 2)
    #expect(await server.documents.count == 3)
  }

  /// #646: the router gives the server another address, and the old one to something else.
  @Test func aMovedServerIsFoundByItsOtherAddress() async throws {
    try await scan(1)
    let connection = try Connection(
      code: code("http://192.168.1.20:8080", others: ["http://kitchen.local:8080"]))
    await server.live(at: "kitchen.local", stranger: "192.168.1.20")
    let report = await (try round(connection)).run(claim: { _ in true }, progress: {})
    #expect(report.sent == 1 && report.trouble == nil)
    #expect(await server.strangerWasGivenToken == false)
    // Next time it is asked first, and what the server added is known. A public one isn't kept.
    #expect(
      report.connection?.addresses.map(\.absoluteString) == [
        "http://kitchen.local:8080", "http://192.168.1.33:8080", "http://192.168.1.20:8080",
      ])
  }

  @Test func onlyAStrangerIsSaidToBeOne() async throws {
    let connection = try Connection(
      code: code("http://192.168.1.20:8080", others: ["http://kitchen.local:8080"]))
    await server.live(at: "elsewhere.local", stranger: "192.168.1.20")
    let report = await (try round(connection)).run(claim: { _ in true }, progress: {})
    #expect(report.trouble == .stranger && report.connection == nil)
    // A server that doesn't know the phone says more than another device does.
    await server.live(at: "kitchen.local", stranger: "192.168.1.20")
    await server.set(stranger: true)
    let unknown = await (try round(connection)).run(claim: { _ in true }, progress: {})
    #expect(unknown.trouble == .unknownPhone)
  }

  @Test func theUsualAddressIsTheOnlyOneAsked() async throws {
    let connection = try Connection(
      code: code("http://kitchen.local:8080", others: ["http://192.168.1.20:8080"]))
    _ = await (try round(connection)).run(claim: { _ in true }, progress: {})
    #expect(await server.paths == ["hello", "stores"])
  }
}
