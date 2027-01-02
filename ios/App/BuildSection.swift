import CaptureKit
import SwiftUI
import UIKit

/// Which build is on this phone, to tell one test build from the next.
struct BuildSection: View {
  private let info = BuildInfo(
    json: Bundle.main.url(forResource: "build", withExtension: "json")
      .flatMap { try? Data(contentsOf: $0) })
  @State private var isCopied = false

  var body: some View {
    Section {
      LabeledContent("Version") { value(Text(verbatim: version)) }
      LabeledContent("Commit") { value(Text(verbatim: info.identity).monospaced()) }
      if let committed = info.committed {
        LabeledContent("Committed") { value(Text(committed, format: Self.time)) }
      }
      if let built = info.built {
        LabeledContent("Built") { value(Text(built, format: Self.time)) }
      }
      Button(isCopied ? "Copied" : "Copy build details") {
        let device = UIDevice.current
        UIPasteboard.general.string = info.line(
          version: version, system: "\(device.systemName) \(device.systemVersion)")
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

  private var version: String {
    Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? "unknown"
  }

  private func value(_ text: Text) -> some View {
    text.foregroundStyle(.caption)
  }
}
