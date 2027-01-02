import CaptureKit
import SwiftUI
import UIKit

/// Which build is on this phone, to tell one test build from the next.
struct BuildSection: View {
  private static let info = BuildInfo(
    json: Bundle.main.url(forResource: "build", withExtension: "json")
      .flatMap { try? Data(contentsOf: $0) })
  @State private var isCopied = false

  /// One line for a bug report.
  static var line: String {
    let device = UIDevice.current
    return info.line(version: version, system: "\(device.systemName) \(device.systemVersion)")
  }

  private var info: BuildInfo { Self.info }

  var body: some View {
    Section {
      LabeledContent("Version") { value(Text(verbatim: Self.version)) }
      LabeledContent("Commit") { value(Text(verbatim: info.identity).monospaced()) }
      if let committed = info.committed {
        LabeledContent("Committed") { value(Text(committed, format: Self.time)) }
      }
      if let built = info.built {
        LabeledContent("Built") { value(Text(built, format: Self.time)) }
      }
      Button(isCopied ? "Copied" : "Copy build details") {
        UIPasteboard.general.string = Self.line
        isCopied = true
      }
    } header: {
      Text("This build").foregroundStyle(.caption)
    } footer: {
      if info.hasChanges {
        Text("Built with changes that aren't in the commit.").foregroundStyle(.caption)
      }
    }
  }

  private static let time = Date.FormatStyle(date: .abbreviated, time: .shortened)

  private static var version: String {
    Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? "unknown"
  }

  private func value(_ text: Text) -> some View {
    text.foregroundStyle(.caption)
  }
}
