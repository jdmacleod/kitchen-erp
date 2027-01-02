import Foundation
import Testing

@testable import CaptureKit

func code(_ address: String, version: Int = 1, token: String = "kerp_invented") -> String {
  """
  {"v":\(version),"address":"\(address)","token_id":"aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa","token":"\(token)"}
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
