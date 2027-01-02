import Foundation

/// Which build of the app this is, as `Config/record-build.sh` wrote it down.
public struct BuildInfo: Equatable, Sendable {
  /// Short, as git prints it. Nil when the build couldn't tell.
  public let commit: String?
  public let committed: Date?
  /// The app was built from files that differ from the commit.
  public let hasChanges: Bool
  public let built: Date?

  public init(json: Data?) {
    struct File: Decodable {
      let commit: String
      let committed: String
      let hasChanges: Bool
      let built: String
    }
    let file = json.flatMap { try? JSONDecoder().decode(File.self, from: $0) }
    commit = file.flatMap { $0.commit.isEmpty ? nil : $0.commit }
    committed = file.flatMap { try? Date($0.committed, strategy: .iso8601) }
    hasChanges = file?.hasChanges ?? false
    built = file.flatMap { try? Date($0.built, strategy: .iso8601) }
  }

  /// "63dc091", or as git writes it after a change, "63dc091-dirty".
  public var identity: String { (commit ?? "unknown") + (hasChanges ? "-dirty" : "") }

  /// One line for a bug report. Times are in UTC, so that two reports compare.
  public func line(version: String, system: String) -> String {
    let time = built.map { ", built \($0.formatted(.iso8601))" } ?? ""
    return "Receipts \(version) (\(identity)\(time)), \(system)"
  }
}
