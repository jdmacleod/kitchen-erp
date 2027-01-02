import AVFoundation
import CaptureKit
import SwiftUI

/// The household's server, as sections of a form: connecting to it, or what it is.
struct ServerSections: View {
  let sync: SyncModel
  /// Nil leaves the stores out.
  let storeCount: Int?
  /// See `scansServerCode`, which the form around these carries.
  let onScan: () -> Void

  @State private var isAskingToDisconnect = false
  @State private var isStillConnected = false

  var body: some View {
    if let connection = sync.connection {
      connected(connection)
    } else if let joining = sync.joining {
      self.joining(joining)
    } else {
      notConnected
    }
  }

  private var notConnected: some View {
    Section {
      Button {
        onScan()
      } label: {
        Label("Scan the server's code", systemImage: "qrcode.viewfinder")
      }
    } header: {
      Text("Server").foregroundStyle(.caption)
    } footer: {
      Text(
        "On your Kitchen ERP server, open Settings, then API tokens, and choose Connect a phone. Receipts stay on this phone until it is connected."
      )
      .foregroundStyle(.caption)
    }
  }

  @ViewBuilder private func joining(_ joining: SyncModel.Joining) -> some View {
    Section {
      addressRow(joining.connection)
      switch joining.step {
      case .explaining:
        Text(
          "iOS will ask whether Receipts may find devices on your local network. Your server is one of them, so choose Allow."
        )
        Button("Continue") { sync.tryJoining() }
      case .ready:
        Text("This code was scanned earlier and hasn't connected yet.")
        Button("Connect") { sync.tryJoining() }
      case .trying:
        LabeledContent("Connecting") { ProgressView() }.accessibilityElement(children: .combine)
      case .failed(let problem):
        Label {
          Text(problem.advice)
        } icon: {
          Image(systemName: "exclamationmark.triangle").foregroundStyle(.caption)
        }
        if problem == .absent(.notAllowed) { SettingsAppButton() }
        if problem != .server(.refusedToken), problem != .server(.unknownPhone) {
          Button("Try again") { sync.tryJoining() }
        }
        checkLink
      }
    } header: {
      Text("Server").foregroundStyle(.caption)
    }
    if joining.step != .trying {
      Section {
        Button("Use another code") { sync.stopJoining() }
      } footer: {
        Text(
          joining.isKept
            ? "This code is kept on the phone until it connects, so you don't need a new one."
            : "This code couldn't be kept on the phone. It works until the app closes, and then you need to scan it again."
        )
        .foregroundStyle(.caption)
      }
    }
  }

  private var checkLink: some View {
    NavigationLink("Check connection") { CheckView(sync: sync) }
  }

  private func addressRow(_ connection: Connection) -> some View {
    NavigationLink {
      AddressView(sync: sync, addresses: connection.addresses)
    } label: {
      LabeledContent("Address") {
        Text(connection.address.absoluteString).foregroundStyle(.caption)
      }
    }
  }

  @ViewBuilder private func connected(_ connection: Connection) -> some View {
    Section {
      addressRow(connection)
      if let storeCount {
        LabeledContent("Stores") { Text(stores(storeCount)).foregroundStyle(.caption) }
      }
      checkLink
    } header: {
      Text("Server").foregroundStyle(.caption)
    } footer: {
      if let trouble = sync.trouble {
        Text(trouble.advice(sync.absence)).foregroundStyle(.caption)
      }
    }
    if sync.absence == .notAllowed { Section { SettingsAppButton() } }
    Section {
      Button("Disconnect", role: .destructive) { isAskingToDisconnect = true }
        .alert("The connection couldn't be removed", isPresented: $isStillConnected) {
          Button("OK", role: .cancel) {}
        } message: {
          Text("Try again.")
        }
        .confirmationDialog(
          "Disconnect from the server?", isPresented: $isAskingToDisconnect,
          titleVisibility: .visible
        ) {
          Button("Disconnect", role: .destructive) {
            if !sync.disconnect() {
              isStillConnected = true
            }
          }
        } message: {
          Text("Receipts stay on this phone. To connect again you need a new code.")
        }
    }
  }

  private func stores(_ count: Int) -> LocalizedStringKey {
    guard let updated = sync.storesUpdatedAt else { return "Not fetched yet" }
    return "\(count), updated \(updated.formatted(.relative(presentation: .named)))"
  }
}

/// The app's own page in the Settings app, which lists the permissions it has asked for.
struct SettingsAppButton: View {
  @Environment(\.openURL) private var openURL

  var body: some View {
    Button("Open the Settings app") {
      if let url = URL(string: UIApplication.openSettingsURLString) { openURL(url) }
    }
  }
}

extension View {
  /// Opens the camera on the server's code when `isRequested` turns true.
  func scansServerCode(_ isRequested: Binding<Bool>, into sync: SyncModel) -> some View {
    modifier(ServerCodeScanning(sync: sync, isRequested: isRequested))
  }
}

private struct ServerCodeScanning: ViewModifier {
  let sync: SyncModel
  @Binding var isRequested: Bool

  @State private var isScanning = false
  @State private var problem: Problem?

  private struct Problem {
    let text: LocalizedStringKey
    var isInSettings = false
  }

  func body(content: Content) -> some View {
    content
      .onChange(of: isRequested) {
        guard isRequested else { return }
        isRequested = false
        scan()
      }
      .sheet(isPresented: $isScanning) { scanner }
      .alert(
        "The phone isn't connected",
        isPresented: Binding {
          problem != nil
        } set: { _ in
          problem = nil
        }, presenting: problem
      ) { problem in
        if problem.isInSettings { SettingsAppButton() }
        Button("OK", role: .cancel) {}
      } message: {
        Text($0.text)
      }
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
        problem = Problem(
          text: "Allow the camera for Receipts in the Settings app, then try again.",
          isInSettings: true)
        return
      }
      if CodeScanner.isAvailable {
        isScanning = true
      } else {
        problem = Problem(text: "This device can't scan codes.")
      }
    }
  }

  private func connect(_ code: String) {
    do throws(ConnectionError) { try sync.join(code: code) } catch {
      problem = Problem(text: error.advice)
    }
  }
}
