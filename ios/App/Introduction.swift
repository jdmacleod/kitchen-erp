import CaptureKit
import SwiftUI

/// The first run: what the app is for, connecting it, and the first receipt. It can be left
/// at any point, since scanning works without a server.
struct Introduction: View {
  let model: ShelfModel
  /// Closes it. True goes straight on to scanning.
  let onFinish: (_ scan: Bool) -> Void

  @State private var isConnecting = false
  @State private var wantsScan = false

  private var sync: SyncModel { model.sync }

  var body: some View {
    NavigationStack {
      Group {
        if sync.connection != nil {
          page(
            "checkmark.circle", "Connected to your server",
            "Scan a receipt, and the app sends it there. It tells you when the server has it.")
        } else if isConnecting || sync.joining != nil {
          Form { ServerSections(sync: sync, storeCount: 0) { wantsScan = true } }
        } else {
          page(
            "doc.text.viewfinder", "Scan your paper receipts",
            "Receipts keeps each scan on this phone and sends it to your own Kitchen ERP server when you are home."
          )
        }
      }
      .safeAreaInset(edge: .bottom) { buttons }
      .scansServerCode($wantsScan, into: sync)
      .navigationBarTitleDisplayMode(.inline)
      .navigationTitle(isConnecting && sync.connection == nil ? "Connect to your server" : "")
    }
  }

  private func page(
    _ symbol: String, _ title: LocalizedStringKey, _ text: LocalizedStringKey
  ) -> some View {
    ScrollView {
      VStack(spacing: 16) {
        Image(systemName: symbol)
          .font(.system(size: 56))
          .foregroundStyle(.tint)
          .accessibilityHidden(true)
        Text(title).font(.title.bold()).accessibilityAddTraits(.isHeader)
        Text(text).foregroundStyle(.caption)
      }
      .multilineTextAlignment(.center)
      .frame(maxWidth: .infinity)
      .padding(.horizontal, 24)
      .padding(.vertical, 32)
    }
  }

  private var buttons: some View {
    VStack(spacing: 8) {
      if sync.connection != nil {
        primary("Scan your first receipt") { onFinish(true) }
        secondary("Not now")
      } else if isConnecting || sync.joining != nil {
        secondary("Connect later")
      } else {
        primary("Connect to your server") { isConnecting = true }
        secondary("Scan first, connect later")
      }
    }
    .padding()
    .background(.bar)
  }

  private func primary(_ title: LocalizedStringKey, action: @escaping () -> Void) -> some View {
    Button(action: action) {
      Text(title).foregroundStyle(.onAccent).frame(maxWidth: .infinity, minHeight: 32)
    }
    .buttonStyle(.borderedProminent)
    .controlSize(.large)
  }

  private func secondary(_ title: LocalizedStringKey) -> some View {
    Button(title) { onFinish(false) }.frame(maxWidth: .infinity, minHeight: 44)
  }
}
