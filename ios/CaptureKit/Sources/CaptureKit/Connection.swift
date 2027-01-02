import CryptoKit
import Foundation

/// Why a scanned code can't connect the phone.
public enum ConnectionError: Error, Equatable, Sendable {
  /// Some other QR code.
  case notACode
  /// Made by a newer server than this app knows.
  case newerVersion
  /// Its address means "this device", so the phone would look for the server on itself.
  case thisDevice
  /// Plain HTTP to somewhere that isn't the home network.
  case notPrivate
}

/// The household's server and this phone's token, from the code that Settings > API tokens
/// > Connect a phone shows once (docs/spec/19, 6A).
public struct Connection: Codable, Equatable, Sendable {
  public let address: URL
  public let tokenID: UUID
  let token: String

  private struct Code: Decodable {
    let address: String
    let tokenId: UUID
    let token: String
  }

  private struct Version: Decodable {
    let v: Int
  }

  public init(code: String) throws(ConnectionError) {
    let data = Data(code.utf8)
    let decoder = JSONDecoder()
    decoder.keyDecodingStrategy = .convertFromSnakeCase
    guard let version = try? decoder.decode(Version.self, from: data) else { throw .notACode }
    guard version.v == 1 else { throw .newerVersion }
    guard let code = try? decoder.decode(Code.self, from: data), !code.token.isEmpty,
      let address = URL(string: code.address), let host = address.host(), !host.isEmpty,
      address.user() == nil, ["", "/"].contains(address.path()), address.query() == nil
    else { throw .notACode }
    guard !Self.isThisDevice(host) else { throw .thisDevice }
    switch address.scheme {
    case "https": break
    case "http": guard Self.isHome(host) else { throw .notPrivate }
    default: throw .notACode
    }
    self.address = address
    tokenID = code.tokenId
    token = code.token
  }

  /// Whether reaching it needs iOS's Local Network permission.
  public var isOnLocalNetwork: Bool { Self.isHome(address.host() ?? "") }

  static func isThisDevice(_ host: String) -> Bool {
    let host = host.lowercased().trimmingCharacters(in: CharacterSet(charactersIn: "[]"))
    if ["localhost", "::1", "::", "0.0.0.0"].contains(host) { return true }
    return host.hasSuffix(".localhost") || host.hasPrefix("127.") && isHome(host)
  }

  /// Names and addresses that can only be on the local network.
  static func isHome(_ host: String) -> Bool {
    let host = host.lowercased().trimmingCharacters(in: CharacterSet(charactersIn: "[]"))
    if host.contains(":") {
      return host == "::1"
        || ["fc", "fd", "fe8", "fe9", "fea", "feb"].contains { host.hasPrefix($0) }
    }
    let parts = host.split(separator: ".", omittingEmptySubsequences: false)
    let numbers = parts.compactMap { UInt8($0) }
    if numbers.count == 4, parts.count == 4 {
      return switch (numbers[0], numbers[1]) {
      case (10, _), (127, _), (192, 168), (169, 254), (172, 16...31): true
      default: false
      }
    }
    return parts.count == 1 && Int(host) == nil || host.hasSuffix(".local")
  }

  /// What only the server that made the token can answer to `nonce`: an HMAC keyed by the
  /// token's hash, both as lower-case hex.
  func isProof(_ proof: String, of nonce: String) -> Bool {
    let hash = SHA256.hash(data: Data(token.utf8)).hex
    guard let given = Data(hex: proof) else { return false }
    return HMAC<SHA256>.isValidAuthenticationCode(
      given, authenticating: Data(nonce.utf8), using: SymmetricKey(data: Data(hash.utf8)))
  }
}

extension Sequence where Element == UInt8 {
  var hex: String { map { String(format: "%02x", $0) }.joined() }
}

extension Data {
  init?(hex: String) {
    guard hex.count.isMultiple(of: 2) else { return nil }
    var bytes: [UInt8] = []
    var rest = Substring(hex)
    while !rest.isEmpty {
      guard let byte = UInt8(rest.prefix(2), radix: 16) else { return nil }
      bytes.append(byte)
      rest = rest.dropFirst(2)
    }
    self.init(bytes)
  }
}
