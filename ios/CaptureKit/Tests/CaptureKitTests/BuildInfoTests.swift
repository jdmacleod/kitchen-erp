import Foundation
import Testing

@testable import CaptureKit

@Suite struct BuildInfoTests {
  private func info(commit: String = "63dc091", hasChanges: Bool = false) -> BuildInfo {
    BuildInfo(
      json: Data(
        """
        {"commit":"\(commit)","committed":"2027-01-02T01:01:00Z","hasChanges":\(hasChanges),"built":"2027-01-02T01:03:00Z"}
        """.utf8))
  }

  @Test func aBuildNamesItsCommitAndTime() {
    #expect(
      info().line(version: "0.1", system: "iOS 27.2")
        == "Receipts 0.1 (63dc091, built 2027-01-02T01:03:00Z), iOS 27.2")
    #expect(info().committed == Date(timeIntervalSince1970: 1_798_851_660))
  }

  @Test func uncommittedChangesShow() {
    #expect(info(hasChanges: true).identity == "63dc091-dirty")
  }

  @Test func aBuildOutsideGitSaysItIsUnknown() {
    #expect(info(commit: "").identity == "unknown")
    for missing in [nil, Data("{}".utf8)] {
      let info = BuildInfo(json: missing)
      #expect(info.line(version: "0.1", system: "iOS 27.2") == "Receipts 0.1 (unknown), iOS 27.2")
    }
  }
}
