import CaptureKit
import Foundation
import Security

/// Keeps the server's address and this phone's token in the Keychain, on this device only.
enum ConnectionVault {
  enum Entry: String {
    case household
    /// Scanned, but the server hasn't answered yet. The web shows a code only once, so it
    /// is kept while the person sorts out what is in the way.
    case scanned
  }

  struct Failure: Error {
    let status: OSStatus
  }

  private static func item(_ entry: Entry) -> [CFString: Any] {
    [
      kSecClass: kSecClassGenericPassword, kSecAttrService: "server-connection",
      kSecAttrAccount: entry.rawValue,
    ]
  }

  /// Nil when the phone isn't connected. Throws when the Keychain won't say.
  static func load(_ entry: Entry) throws -> Connection? {
    var query = item(entry)
    query[kSecReturnData] = true
    var found: CFTypeRef?
    let status = SecItemCopyMatching(query as CFDictionary, &found)
    if status == errSecItemNotFound { return nil }
    guard status == errSecSuccess, let data = found as? Data else { throw Failure(status: status) }
    return try? JSONDecoder().decode(Connection.self, from: data)
  }

  static func save(_ connection: Connection, as entry: Entry) throws {
    let data = try JSONEncoder().encode(connection)
    // Replaced in one step: cleared first, a failure would leave the phone without a token.
    let update = SecItemUpdate(
      item(entry) as CFDictionary, [kSecValueData: data] as CFDictionary)
    if update == errSecSuccess { return }
    guard update == errSecItemNotFound else { throw Failure(status: update) }
    var new = item(entry)
    new[kSecValueData] = data
    new[kSecAttrAccessible] = kSecAttrAccessibleWhenUnlockedThisDeviceOnly
    let status = SecItemAdd(new as CFDictionary, nil)
    guard status == errSecSuccess else { throw Failure(status: status) }
  }

  static func clear(_ entry: Entry) throws {
    let status = SecItemDelete(item(entry) as CFDictionary)
    guard status == errSecSuccess || status == errSecItemNotFound else {
      throw Failure(status: status)
    }
  }
}
