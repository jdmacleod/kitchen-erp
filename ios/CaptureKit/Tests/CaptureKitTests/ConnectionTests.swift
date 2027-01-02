import Foundation
import Testing

@testable import CaptureKit

func code(
  _ address: String, version: Int = 1, token: String = "kerp_invented", others: [String]? = nil
) -> String {
  let more = others.map { #","addresses":["\#($0.joined(separator: #"",""#))"]"# } ?? ""
  return """
    {"v":\(version),"address":"\(address)","token_id":"aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa","token":"\(token)"\(more)}
    """
}

@Suite struct ConnectionTests {
  @Test(arguments: [
    "http://kitchen.local:8080", "http://kitchen:8080", "http://192.168.1.20:8080",
    "http://10.0.0.4", "http://172.16.0.9:8080", "http://[fd00::4]:8080",
    "https://kitchen.example.org",
  ])
  func aHomeServerConnects(address: String) throws {
    #expect(try Connection(code: code(address)).address.absoluteString == address)
  }

  /// 6C, Network: any other plain HTTP is refused.
  @Test(arguments: [
    "http://kitchen.example.org", "http://8.8.8.8", "http://172.32.0.1", "http://192.169.1.1",
    "http://[2001:db8::1]", "http://192.168.1.20.example.org", "http://" + "3232" + "235796",
  ])
  func plainHTTPElsewhereIsRefused(address: String) {
    #expect(throws: ConnectionError.notPrivate) { try Connection(code: code(address)) }
  }

  /// What the web app fills in when it is opened on the server itself.
  @Test(arguments: [
    "http://localhost:8080", "http://127.0.0.1:8080", "http://127.1.2.3", "http://[::1]:8080",
    "http://0.0.0.0:8080", "https://LOCALHOST", "http://kitchen.localhost",
  ])
  func anAddressThatMeansThePhoneItselfIsRefused(address: String) {
    #expect(throws: ConnectionError.thisDevice) { try Connection(code: code(address)) }
  }

  @Test func otherCodesAreNotConnections() {
    for text in [
      "", "https://example.org", "{}", #"{"v":1}"#, code("ftp://kitchen.local"),
      code("http://name" + "@kitchen.local"), code("http://kitchen.local/else"),
      code("http://kitchen.local", token: ""),
    ] {
      #expect(throws: ConnectionError.notACode) { try Connection(code: text) }
    }
    #expect(throws: ConnectionError.newerVersion) {
      try Connection(code: code("http://kitchen.local", version: 2))
    }
  }

  @Test func otherAddressesFollowTheSameRules() throws {
    let others = [
      "http://192.168.1.20:8080", "http://localhost:8080", "http://8.8.8.8", "nonsense",
      "http://kitchen.local:8080/", "http://192.168.1.20:8080", "https://kitchen.example.org",
    ]
    let connection = try Connection(code: code("http://kitchen.local:8080", others: others))
    #expect(
      connection.addresses.map(\.absoluteString) == [
        "http://kitchen.local:8080", "http://192.168.1.20:8080", "https://kitchen.example.org",
      ])
    let many = (1...9).map { "http://192.168.1.\($0)" }
    #expect(
      try Connection(code: code("http://kitchen.local", others: many)).addresses.count
        == Connection.mostAddresses)
  }

  @Test func aTypedAddressGoesFirst() throws {
    let connection = try Connection(code: code("http://192.168.1.20:8080"))
    let moved = try connection.moved(to: " kitchen.local:8080 ")
    #expect(
      moved.addresses.map(\.absoluteString) == [
        "http://kitchen.local:8080", "http://192.168.1.20:8080",
      ])
    #expect(moved.token == connection.token && moved.tokenID == connection.tokenID)
    #expect(throws: ConnectionError.thisDevice) { try connection.moved(to: "localhost:8080") }
    #expect(throws: ConnectionError.notPrivate) { try connection.moved(to: "example.org") }
    #expect(throws: ConnectionError.notACode) { try connection.moved(to: "") }
  }

  @Test func typedMistakesPushOutTheOldestAddress() throws {
    var connection = try Connection(code: code("http://kitchen.local"))
    for number in 1...9 { connection = try connection.moved(to: "192.168.1.\(number)") }
    #expect(
      connection.addresses.map(\.absoluteString)
        == (5...9).reversed().map { "http://192.168.1.\($0)" })
  }

  /// Saved while a round was still sending, so the round's report is the older of the two.
  @Test func aCorrectionOutlastsTheRoundItInterrupted() throws {
    let old = try Connection(code: code("http://192.168.1.20"))
    let found = old.learning(from: Data(#"{"addresses":["http://192.168.1.33"]}"#.utf8))
    let corrected = try old.moved(to: "kitchen.local")
    #expect(
      corrected.after(found, from: old).addresses.map(\.absoluteString) == [
        "http://kitchen.local", "http://192.168.1.20", "http://192.168.1.33",
      ])
    #expect(old.after(found, from: old) == found)
  }

  /// A refused Local Network permission must not stop one that doesn't need it.
  @Test(arguments: [
    ("http://192.168.1.20", nil, true), ("http://192.168.1.20", ["http://kitchen.local"], true),
    ("http://192.168.1.20", ["https://kitchen.example.org"], false),
    ("https://kitchen.example.org", ["http://kitchen.local"], false),
  ])
  func onlyHomeAddressesNeedTheLocalNetwork(
    address: String, others: [String]?, isOnlyThere: Bool
  ) throws {
    let connection = try Connection(code: code(address, others: others))
    #expect(connection.isOnlyOnLocalNetwork == isOnlyThere)
  }

  /// What the first version of the app put in the Keychain.
  @Test func aConnectionKeptEarlierStillOpens() throws {
    let connection = try Connection(code: code("http://kitchen.local:8080"))
    let kept = try JSONEncoder().encode(connection)
    #expect(!String(decoding: kept, as: UTF8.self).contains("others"))
    #expect(try JSONDecoder().decode(Connection.self, from: kept) == connection)
  }

  /// Worked out separately, as the server does it: HMAC-SHA256 keyed by the token's hash.
  @Test func theProofMatchesTheServers() throws {
    let connection = try Connection(code: code("http://kitchen.local"))
    let nonce = "a-nonce-of-some-length"
    let proof = [
      "7192653699c9c081526e2938a70e360c", "abd3f89aa0a3f51ea2a32031d3b0e8a1",
    ].joined()
    #expect(connection.isProof(proof, of: nonce))
    #expect(!connection.isProof(proof, of: nonce + "x"))
    #expect(!connection.isProof(String(proof.dropLast(2)), of: nonce))
    #expect(!connection.isProof("", of: nonce) && !connection.isProof("zz", of: nonce))
  }
}
