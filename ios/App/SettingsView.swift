import AVFoundation
import CaptureKit
import SwiftUI

/// The connection to the household's server.
struct SettingsView: View {
  let sync: SyncModel
  let storeCount: Int
  /// Asked for after iOS's question, since sending may go on while that is open.
  let unsentCount: () -> Int

  @State private var isScanning = false
  @State private var isConnecting = false
  @State private var isAskingToDisconnect = false
  @State private var problem: LocalizedStringKey?
  @State private var badge: Badge.Permission?
  @Environment(\.dismiss) private var dismiss

  var body: some View {
    NavigationStack {
      Form {
        if let connection = sync.connection {
          connected(connection)
        } else {
          notConnected
        }
        badgeSection
      }
      .task { badge = await Badge.permission() }
      .navigationTitle("Settings")
      .navigationBarTitleDisplayMode(.inline)
      .toolbar {
        ToolbarItem(placement: .confirmationAction) { Button("Done") { dismiss() } }
      }
      .sheet(isPresented: $isScanning) { scanner }
      .alert(
        "The phone isn't connected",
        isPresented: Binding {
          problem != nil
        } set: { _ in
          problem = nil
        }, presenting: problem
      ) { _ in
        Button("OK", role: .cancel) {}
      } message: {
        Text($0)
      }
    }
  }

  @ViewBuilder private var badgeSection: some View {
    if let badge {
      Section {
        if badge == .notAsked {
          Button("Show the count on the app's icon") {
            Task {
              await Badge.ask()
              self.badge = await Badge.permission()
              await Badge.show(unsentCount())
            }
          }
        } else {
          LabeledContent("Count on the app's icon") {
            Text(badge == .on ? "On" : "Off").foregroundStyle(.caption)
          }
        }
      } footer: {
        Text(
          badge == .off
            ? "To show how many receipts are only on this phone, allow badges for Receipts in the Settings app."
            : "How many receipts are only on this phone. iOS calls this a notification; Receipts sends no others."
        )
        .foregroundStyle(.caption)
      }
    }
  }

  private var notConnected: some View {
    Section {
      Button {
        scan()
      } label: {
        if isConnecting {
          ProgressView().accessibilityLabel("Connecting")
        } else {
          Label("Scan the server's code", systemImage: "qrcode.viewfinder")
        }
      }
      .disabled(isConnecting)
    } header: {
      Text("Server").foregroundStyle(.caption)
    } footer: {
      Text(
        "On your Kitchen ERP server, open Settings, then API tokens, and choose Connect a phone. Receipts stay on this phone until it is connected."
      )
      .foregroundStyle(.caption)
    }
  }

  @ViewBuilder private func connected(_ connection: Connection) -> some View {
    Section {
      LabeledContent("Address") {
        Text(connection.address.absoluteString).foregroundStyle(.caption)
      }
      LabeledContent("Stores") { Text(stores).foregroundStyle(.caption) }
    } header: {
      Text("Server").foregroundStyle(.caption)
    } footer: {
      if let trouble = sync.trouble {
        Text(trouble.advice).foregroundStyle(.caption)
      }
    }
    Section {
      Button("Disconnect", role: .destructive) { isAskingToDisconnect = true }
        .confirmationDialog(
          "Disconnect from the server?", isPresented: $isAskingToDisconnect,
          titleVisibility: .visible
        ) {
          Button("Disconnect", role: .destructive) {
            if !sync.disconnect() { problem = "The connection couldn't be removed. Try again." }
          }
        } message: {
          Text("Receipts stay on this phone. To connect again you need a new code.")
        }
    }
  }

  private var stores: LocalizedStringKey {
    guard let updated = sync.storesUpdatedAt else { return "Not fetched yet" }
    return "\(storeCount), updated \(updated.formatted(.relative(presentation: .named)))"
  }

  private var scanner: some View {
    NavigationStack {
      CodeScanner { code in
        isScanning = false
        connect(code)
      }
      .ignoresSafeArea(edges: .bottom)
      .navigationTitle("Scan the server's code")
      .navigationBarTitleDisplayMode(.inline)
      .toolbar {
        ToolbarItem(placement: .cancellationAction) { Button("Cancel") { isScanning = false } }
      }
    }
  }

  private func scan() {
    #if DEBUG
      if let code = SampleReceipts.connectionCode { return connect(code) }
    #endif
    Task {
      guard await AVCaptureDevice.requestAccess(for: .video) else {
        problem = "Allow the camera for Receipts in the Settings app, then try again."
        return
      }
      if CodeScanner.isAvailable {
        isScanning = true
      } else {
        problem = "This device can't scan codes."
      }
    }
  }

  private func connect(_ code: String) {
    isConnecting = true
    Task {
      defer { isConnecting = false }
      do throws(SyncModel.ConnectProblem) { try await sync.connect(code: code) } catch {
        problem = error.advice
      }
    }
  }
}

extension SyncModel.ConnectProblem {
  var advice: LocalizedStringKey {
    switch self {
    case .code(.notACode): "That isn't a Kitchen ERP connection code."
    case .code(.newerVersion): "This code is from a newer server. Update the app first."
    case .code(.notPrivate):
      "The server's address is outside your home network and isn't encrypted. Use an https address."
    case .server(.refusedToken): "The server no longer accepts this code. Make a new one."
    case .server(.unknownPhone):
      "A Kitchen ERP server answered, but it doesn't know this phone's code. Make a new one."
    case .server(let trouble): trouble.advice
    case .notKept: "The connection couldn't be kept on this phone. Try again."
    }
  }
}

extension ServerTrouble {
  /// A few words for the list.
  var summary: LocalizedStringKey {
    switch self {
    case .unreachable: "Waiting for home"
    case .stranger: "Not your server"
    case .refusedToken, .unknownPhone: "Connect again to send"
    case .unwell: "The server had a problem"
    }
  }

  var advice: LocalizedStringKey {
    switch self {
    case .unreachable:
      "The server didn't answer. This is normal away from home. At home, check that Local Network is on for Receipts in the Settings app."
    case .stranger:
      "Something else answered at the server's address, so nothing was sent to it."
    case .refusedToken:
      "The server no longer accepts this phone. Disconnect, then scan a new code. Your receipts are safe."
    case .unknownPhone:
      "The server doesn't know this phone. Its access was probably removed there. Disconnect, then scan a new code. Your receipts are safe."
    case .unwell: "The server answered with an error. Receipts are kept and tried again."
    }
  }
}
