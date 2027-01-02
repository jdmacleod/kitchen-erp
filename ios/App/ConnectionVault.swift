import CaptureKit
import Foundation
import Security

/// Keeps the server's address and this phone's token in the Keychain, on this device only.
enum ConnectionVault {
  struct Failure: Error {
    let status: OSStatus
  }

  private static var item: [CFString: Any] {
    [
      kSecClass: kSecClassGenericPassword, kSecAttrService: "server-connection",
      kSecAttrAccount: "household",
    ]
  }

  /// Nil when the phone isn't connected. Throws when the Keychain won't say.
  static func load() throws -> Connection? {
    var query = item
    query[kSecReturnData] = true
    var found: CFTypeRef?
    let status = SecItemCopyMatching(query as CFDictionary, &found)
    if status == errSecItemNotFound { return nil }
    guard status == errSecSuccess, let data = found as? Data else { throw Failure(status: status) }
    return try? JSONDecoder().decode(Connection.self, from: data)
  }

  static func save(_ connection: Connection) throws {
    try clear()
    var new = item
    new[kSecValueData] = try JSONEncoder().encode(connection)
    new[kSecAttrAccessible] = kSecAttrAccessibleWhenUnlockedThisDeviceOnly
    let status = SecItemAdd(new as CFDictionary, nil)
    guard status == errSecSuccess else { throw Failure(status: status) }
  }

  static func clear() throws {
    let status = SecItemDelete(item as CFDictionary)
    guard status == errSecSuccess || status == errSecItemNotFound else {
      throw Failure(status: status)
    }
  }
}
