import Foundation
import Network
import Testing

@testable import CaptureKit

@Suite struct ReachTests {
  /// A port on this Mac that answers until the returned listener is cancelled.
  private func listen() async throws -> (NWListener, URL) {
    let parameters = NWParameters.tcp
    parameters.requiredInterfaceType = .loopback
    let listener = try NWListener(using: parameters)
    listener.newConnectionHandler = { $0.start(queue: .global()) }
    listener.start(queue: .global())
    for _ in 0..<100 where listener.state != .ready { try await Task.sleep(for: .milliseconds(20)) }
    let port = try #require(listener.port?.rawValue)
    return (listener, try #require(URL(string: "http://127.0.0.1:\(port)")))
  }

  @Test func somethingThatAnswersIsReached() async throws {
    let (listener, address) = try await listen()
    #expect(await Reach.absence(at: address) == nil)
    listener.cancel()
  }

  @Test func aStoppedServerGivesNoAnswer() async throws {
    let (listener, address) = try await listen()
    listener.cancel()
    try await Task.sleep(for: .milliseconds(100))
    #expect(await Reach.absence(at: address, patience: .seconds(2)) == .noAnswer)
  }

  @Test(arguments: ["no-such-kitchen.local", "no-such-kitchen.invalid"])
  func anUnknownNameIsSaidToBe(name: String) async throws {
    let address = try #require(URL(string: "http://\(name):8080"))
    #expect(await Reach.absence(at: address, patience: .seconds(1)) == .nameNotFound)
  }

  /// Time spent on iOS's own question doesn't use up the patience.
  @Test func itWaitsWhileTheSystemIsAsking() async throws {
    let asked = Counter()
    let address = try #require(URL(string: "http://192.0.2.1:9"))  // kept for documentation
    _ = await Reach.absence(at: address, patience: .milliseconds(200)) { await asked.next() <= 5 }
    #expect(await asked.count >= 7)
  }

  @Test func eachFailureIsToldApart() {
    let denied = NWError.dns(DNSServiceErrorType(kDNSServiceErr_PolicyDenied))
    let unknown = NWError.dns(DNSServiceErrorType(kDNSServiceErr_NoSuchRecord))
    #expect(Reach.reason(for: denied, isOffline: true) == .notAllowed)
    #expect(Reach.reason(for: unknown, isOffline: false) == .nameNotFound)
    #expect(Reach.reason(for: unknown, isOffline: true) == .noWiFi)
    #expect(Reach.reason(for: .posix(.ENETDOWN), isOffline: true) == .noWiFi)
    #expect(Reach.reason(for: .posix(.ETIMEDOUT), isOffline: false) == .noAnswer)
  }
}

private actor Counter {
  private(set) var count = 0
  func next() -> Int {
    count += 1
    return count
  }
}
