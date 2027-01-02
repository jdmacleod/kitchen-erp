import Foundation
import Network

/// Goes through what syncing needs, one step at a time, and stops at the first that fails
/// (docs/spec/19, 6C). It sends no receipt and keeps nothing.
public struct ConnectionCheck: Equatable, Sendable {
  public enum Step: String, CaseIterable, Sendable {
    case network = "on a network"
    case permission = "local network allowed"
    case answer = "something answers"
    case identity = "a Kitchen ERP server"
    case access = "accepts this phone"
    case stores = "store list arrives"
  }

  public enum Fault: Error, Equatable, Sendable {
    case absent(Absence)
    case server(ServerTrouble)
  }

  public enum Outcome: Equatable, Sendable {
    case passed
    case running
    case failed(Fault)
    case notReached
  }

  private var passed = 0
  public private(set) var fault: Fault?
  /// What happened, for the report. Holds no address, key or name.
  private var notes: [String] = []

  public init() {}

  public var isGood: Bool { passed == Step.allCases.count }
  public var isFinished: Bool { isGood || fault != nil }

  public func outcome(of step: Step) -> Outcome {
    let place = Step.allCases.firstIndex(of: step) ?? 0
    if place < passed { return .passed }
    guard place == passed else { return .notReached }
    return fault.map { .failed($0) } ?? .running
  }

  private mutating func reach(_ step: Step, fault: Fault? = nil) {
    passed = Step.allCases.firstIndex(of: step) ?? 0
    self.fault = fault
  }

  /// `progress` follows each step that passes.
  public static func run(
    _ connection: Connection, reach: @escaping @Sendable (URL) async -> Absence?,
    exchange: @escaping Server.Exchange = Server.overTheNetwork,
    progress: @Sendable (ConnectionCheck) async -> Void = { _ in }
  ) async -> ConnectionCheck {
    var check = ConnectionCheck()
    let absences = await probe(connection.addresses, reach)
    for (place, address) in connection.addresses.enumerated() {
      let found = absences[place].map { $0?.code ?? "answered" } ?? "not waited for"
      check.notes.append("address \(place + 1) (\(kind(of: address))): \(found)")
    }
    if let absence = worst(of: Array(absences.values)) {
      switch absence {
      case .noWiFi: check.reach(.network, fault: .absent(absence))
      case .notAllowed: check.reach(.permission, fault: .absent(absence))
      case .nameNotFound, .noAnswer: check.reach(.answer, fault: .absent(absence))
      }
      return check
    }
    check.reach(.identity)
    await progress(check)

    let log = Log()
    let noted: Server.Exchange = { request, body in
      let name = request.url?.lastPathComponent ?? ""
      do {
        let (data, response) = try await exchange(request, body)
        await log.add("\(name): HTTP \(response.statusCode)")
        return (data, response)
      } catch {
        // Only the code: the error's own words hold the address.
        let error = error as NSError
        await log.add("\(name): \(error.domain) \(error.code)")
        throw error
      }
    }
    do throws(ServerTrouble) {
      let found = try await Server.find(connection, exchange: noted)
      check.reach(.access)
      await progress(check)
      let list = try await Server(found, exchange: noted).stores()
      check.reach(.stores)
      guard StoreList.isReadable(list) else { throw .unwell }
      check.passed = Step.allCases.count
    } catch {
      check.fail(error)
    }
    check.notes += await log.lines
    return check
  }

  /// What keeps each address from answering, by place. Once one answers, the others get
  /// only a moment more, for the report: an old address mustn't hold up the check.
  private static func probe(
    _ addresses: [URL], _ reach: @escaping @Sendable (URL) async -> Absence?
  ) async -> [Int: Absence?] {
    await withTaskGroup(of: (place: Int, absence: Absence?)?.self) { group in
      for (place, address) in addresses.enumerated() {
        group.addTask { (place, await reach(address)) }
      }
      var found: [Int: Absence?] = [:]
      var hasAnswer = false
      for await result in group {
        guard let result else { break }  // the moment is over
        found[result.place] = .some(result.absence)
        if found.count == addresses.count { break }
        if result.absence == nil, !hasAnswer {
          hasAnswer = true
          group.addTask {
            try? await Task.sleep(for: .milliseconds(500))
            return nil
          }
        }
      }
      group.cancelAll()
      return found
    }
  }

  private mutating func fail(_ trouble: ServerTrouble) {
    let isProven = outcome(of: .identity) == .passed
    switch trouble {
    case .unreachable: reach(isProven ? .stores : .answer, fault: .absent(.noAnswer))
    case .stranger: reach(.identity, fault: .server(trouble))
    case .unknownPhone, .refusedToken: reach(.access, fault: .server(trouble))
    case .unwell: reach(isProven ? .stores : .identity, fault: .server(trouble))
    }
  }

  /// Nil if anything answered. Otherwise the one that says most about the phone itself.
  private static func worst(of absences: [Absence?]) -> Absence? {
    let found = absences.compactMap(\.self)
    guard found.count == absences.count else { return nil }
    return [.notAllowed, .noWiFi, .noAnswer].first(where: found.contains) ?? found.first
  }

  /// Enough to see what kind of address it is, and not which.
  private static func kind(of address: URL) -> String {
    let host = (address.host(percentEncoded: false) ?? "")
      .trimmingCharacters(in: CharacterSet(charactersIn: "[]"))
    let isNumber = IPv4Address(host) != nil || IPv6Address(host) != nil
    let form = isNumber ? "number" : host.lowercased().hasSuffix(".local") ? ".local name" : "name"
    let place = Connection.isHome(host) ? "home" : "public"
    let port = address.port.map { ", port \($0)" } ?? ""
    return "\(address.scheme ?? ""), \(place) \(form)\(port)"
  }

  /// For a bug report: the steps, the codes and the build. It never holds the key, the
  /// server's address, a store's name or anything from a receipt.
  public func report(build: String, at time: Date) -> String {
    let steps = Step.allCases.map { step in
      let words =
        switch outcome(of: step) {
        case .passed: "passed"
        case .running, .notReached: "not checked"
        case .failed(.absent(let absence)): "failed (\(absence.code))"
        case .failed(.server(let trouble)): "failed (\(trouble.code))"
        }
      return "- \(step.rawValue): \(words)"
    }
    let head = ["Receipts connection check, \(time.formatted(.iso8601))", build]
    return (head + steps + notes.map { "- \($0)" }).joined(separator: "\n")
  }

  private actor Log {
    private(set) var lines: [String] = []
    func add(_ line: String) { lines.append(line) }
  }
}

extension Absence {
  fileprivate var code: String {
    switch self {
    case .noWiFi: "no-wifi"
    case .notAllowed: "local-network-denied"
    case .nameNotFound: "name-not-found"
    case .noAnswer: "no-answer"
    }
  }
}

extension ServerTrouble {
  fileprivate var code: String {
    switch self {
    case .unreachable: "unreachable"
    case .stranger: "not-kitchen-erp"
    case .unknownPhone: "unknown-phone"
    case .refusedToken: "refused-token"
    case .unwell: "server-error"
    }
  }
}
