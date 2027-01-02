import CaptureKit
import SwiftUI

/// The connection to the server, what the app may use, and which build it is.
struct SettingsView: View {
  let model: ShelfModel
  /// Shows the introduction again, once this is closed.
  let onIntroduce: () -> Void

  @State private var wantsScan = false
  @Environment(\.dismiss) private var dismiss

  var body: some View {
    NavigationStack {
      Form {
        ServerSections(sync: model.sync, storeCount: model.stores.count) { wantsScan = true }
        PermissionsSection(model: model)
        Section {
          Button("Show the introduction") {
            onIntroduce()
            dismiss()
          }
        }
        BuildSection()
      }
      .scansServerCode($wantsScan, into: model.sync)
      .navigationTitle("Settings")
      .navigationBarTitleDisplayMode(.inline)
      .toolbar {
        ToolbarItem(placement: .confirmationAction) { Button("Done") { dismiss() } }
      }
    }
  }
}
