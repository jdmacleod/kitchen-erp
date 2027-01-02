import Foundation
import Network

/// Why nothing answers at the server's address.
public enum Absence: Error, Equatable, Sendable {
  /// On no network, or only a mobile one, which a home server can't be reached over.
  case noWiFi
  /// iOS keeps the app off the local network until the person allows it.
  case notAllowed
  /// The network doesn't know the server's name.
  case nameNotFound
  case noAnswer
}

/// Finds out whether anything answers at an address, by opening a connection and closing it
/// without sending a word. URLSession can't say why it failed; this can, and it waits while
/// iOS is still asking about the local network instead of failing (Apple's TN3179).
public enum Reach {
  /// Nil once something answers. `isAsking` is true while iOS has its own question on the
  /// screen: that time doesn't count towards `patience`.
  public static func absence(
    at address: URL, patience: Duration = .seconds(5),
    isAsking: @Sendable () async -> Bool = { false }
  ) async -> Absence? {
    guard let name = address.host(percentEncoded: false),
      let port = NWEndpoint.Port(
        rawValue: UInt16(clamping: address.port ?? (address.scheme == "https" ? 443 : 80)))
    else { return .nameNotFound }
    let host = name.trimmingCharacters(in: CharacterSet(charactersIn: "[]"))
    let connection = NWConnection(host: NWEndpoint.Host(host), port: port, using: .tcp)
    connection.start(queue: .global(qos: .userInitiated))
    defer { connection.cancel() }

    let step = Duration.milliseconds(100)
    var waited = Duration.zero
    var found = Absence.noAnswer
    while waited < patience, !Task.isCancelled {
      switch connection.state {
      case .ready: return nil
      case .waiting(let error), .failed(let error):
        found = reason(for: error, on: connection.currentPath)
        // Something there turned it away: more time won't change that.
        if case .posix(.ECONNREFUSED) = error { return found }
      default: found = hasOnlyMobile(connection.currentPath) ? .noWiFi : .noAnswer
      }
      try? await Task.sleep(for: step)
      if await !isAsking() { waited += step }
    }
    return found
  }

  private static func reason(for error: NWError, on path: NWPath?) -> Absence {
    if path?.unsatisfiedReason == .localNetworkDenied { return .notAllowed }
    return reason(for: error, isOffline: path?.status == .unsatisfied || hasOnlyMobile(path))
  }

  static func reason(for error: NWError, isOffline: Bool) -> Absence {
    if case .dns(let code) = error, code == DNSServiceErrorType(kDNSServiceErr_PolicyDenied) {
      return .notAllowed
    }
    if isOffline { return .noWiFi }
    if case .dns = error { return .nameNotFound }
    return .noAnswer
  }

  private static func hasOnlyMobile(_ path: NWPath?) -> Bool {
    guard let interfaces = path?.availableInterfaces, !interfaces.isEmpty else { return false }
    return interfaces.allSatisfy { $0.type == .cellular }
  }
}
