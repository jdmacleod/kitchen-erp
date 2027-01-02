import Foundation
import Testing

@testable import CaptureKit

@Suite struct ConnectionCheckTests {
  private let server = FakeServer()

  private func check(
    _ absences: [String: Absence] = [:], others: [String]? = nil
  ) async throws -> ConnectionCheck {
    let connection = try Connection(code: code("http://kitchen.local:8080", others: others))
    return await ConnectionCheck.run(connection) {
      absences[$0.host() ?? ""]
    } exchange: { [server] in
      try await server.answer($0, $1)
    }
  }

  private func failed(_ check: ConnectionCheck) -> ConnectionCheck.Step? {
    ConnectionCheck.Step.allCases.first {
      if case .failed = check.outcome(of: $0) { true } else { false }
    }
  }

  @Test func aGoodConnectionPassesEveryStepAndSendsNothing() async throws {
    let check = try await check()
    #expect(check.isGood && check.fault == nil)
    #expect(ConnectionCheck.Step.allCases.allSatisfy { check.outcome(of: $0) == .passed })
    #expect(await server.paths == ["hello", "stores"])
  }

  @Test(
    arguments: [
      (Absence.noWiFi, ConnectionCheck.Step.network), (.notAllowed, .permission),
      (.nameNotFound, .answer), (.noAnswer, .answer),
    ])
  func whatKeepsItFromBeingReached(absence: Absence, step: ConnectionCheck.Step) async throws {
    let check = try await check(["kitchen.local": absence])
    #expect(failed(check) == step && check.fault == .absent(absence))
    #expect(await server.paths.isEmpty)
  }

  @Test func laterStepsAreNotReached() async throws {
    let check = try await check(["kitchen.local": .notAllowed])
    #expect(check.outcome(of: .network) == .passed)
    #expect(check.outcome(of: .answer) == .notReached)
    #expect(check.isFinished && !check.isGood)
  }

  @Test func oneAddressThatAnswersIsEnough() async throws {
    let others = ["http://192.168.1.20:8080"]
    await server.live(at: "192.168.1.20")
    #expect(try await check(["kitchen.local": .nameNotFound], others: others).isGood)
    // None does: what says more about the phone is what's shown.
    let none = try await check(
      ["kitchen.local": .nameNotFound, "192.168.1.20": .notAllowed], others: others)
    #expect(none.fault == .absent(.notAllowed))
  }

  /// An old address that swallows everything would otherwise cost its whole time limit.
  @Test func anAddressThatSaysNothingDoesNotHoldItUp() async throws {
    let connection = try Connection(
      code: code("http://kitchen.local:8080", others: ["http://192.168.1.20:8080"]))
    let start = ContinuousClock.now
    let check = await ConnectionCheck.run(connection) { address in
      guard address.host() == "192.168.1.20" else { return nil }
      try? await Task.sleep(for: .seconds(60))
      return .noAnswer
    } exchange: { [server] in
      try await server.answer($0, $1)
    }
    #expect(check.isGood)
    #expect(ContinuousClock.now - start < .seconds(20))
    #expect(
      check.report(build: "", at: .now)
        .contains("address 2 (http, home number, port 8080): not waited for"))
  }

  @Test func anotherDeviceIsNotAServer() async throws {
    await server.live(at: nil, stranger: "kitchen.local")
    let check = try await check()
    #expect(failed(check) == .identity && check.fault == .server(.stranger))
    #expect(await server.wasGivenToken == false)
  }

  /// The server keeps from saying that a phone's access was removed, but its answer still
  /// shows that it is a Kitchen ERP.
  @Test func aRemovedPhoneIsToldSo() async throws {
    await server.set(stranger: true)
    let check = try await check()
    #expect(failed(check) == .access && check.fault == .server(.unknownPhone))
    #expect(await server.wasGivenToken == false)
  }

  @Test(
    arguments: [
      (401, ConnectionCheck.Step.access, ServerTrouble.refusedToken),
      (403, .access, .refusedToken), (500, .stores, .unwell),
    ])
  func theStoreListIsRefused(
    status: Int, step: ConnectionCheck.Step, trouble: ServerTrouble
  ) async throws {
    await server.setList(status: status)
    let check = try await check()
    #expect(failed(check) == step && check.fault == .server(trouble))
  }

  @Test func aStoreListThatCannotBeReadFails() async throws {
    await server.setList(items: #"{"nonsense":1}"#)
    #expect(failed(try await check()) == .stores)
  }

  @Test func aServerInTroubleIsNotCalledAStranger() async throws {
    await server.setHello(status: 503)
    let check = try await check()
    #expect(failed(check) == .identity && check.fault == .server(.unwell))
  }

  /// It took the connection and then said nothing a server would.
  @Test func anAnswerThatBreaksOffIsNone() async throws {
    await server.set(away: true)
    let check = try await check()
    #expect(failed(check) == .answer && check.fault == .absent(.noAnswer))
    #expect(check.report(build: "", at: .now).contains("hello: NSURLErrorDomain -1004"))
  }

  /// Whatever happens, the report can be pasted anywhere.
  @Test func theReportHoldsNothingPrivate() async throws {
    await server.setList(
      items: """
        {"id":"\(UUID().uuidString)","vendor_name":"Plum Hollow Farm","location_name":"Shop",
         "lat":"0.0004","lon":"-30"}
        """)
    let others = ["http://192.168.1.20:8080", "https://kitchen.example.org"]
    let good = try await check(["192.168.1.20": .noAnswer], others: others)
    await server.set(stranger: true)
    let unknown = try await check(others: others)
    await server.set(away: true)
    let broken = try await check(others: others)
    let time = Date(timeIntervalSince1970: 0)
    for check in [good, unknown, broken] {
      let report = check.report(build: "Receipts 0.1 (abc1234), iOS 27", at: time)
      let secrets = [
        "kerp_", "aaaaaaaa", "kitchen.", "192.168", "example", "Plum", "Shop", "Bearer", "0.0004",
      ]
      for secret in secrets { #expect(!report.contains(secret), "\(secret) in \(report)") }
    }
    #expect(
      good.report(build: "Receipts 0.1 (abc1234), iOS 27", at: time) == """
        Receipts connection check, 1970-01-01T00:00:00Z
        Receipts 0.1 (abc1234), iOS 27
        - on a network: passed
        - local network allowed: passed
        - something answers: passed
        - a Kitchen ERP server: passed
        - accepts this phone: passed
        - store list arrives: passed
        - address 1 (http, home .local name, port 8080): answered
        - address 2 (http, home number, port 8080): no-answer
        - address 3 (https, public name): answered
        - hello: HTTP 200
        - stores: HTTP 200
        """)
  }
}
