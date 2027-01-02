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
  @State private var isAskingToDisconnect = false
  @State private var problem: Problem?
  @State private var badge: Badge.Permission?
  @Environment(\.dismiss) private var dismiss
  @Environment(\.openURL) private var openURL

  private struct Problem {
    let text: LocalizedStringKey
    var isInSettings = false
  }

  var body: some View {
    NavigationStack {
      Form {
        if let connection = sync.connection {
          connected(connection)
        } else if let joining = sync.joining {
          self.joining(joining)
        } else {
          notConnected
        }
        badgeSection
        BuildSection()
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
      ) { problem in
        if problem.isInSettings { settingsButton }
        Button("OK", role: .cancel) {}
      } message: {
        Text($0.text)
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
        if problem == .absent(.notAllowed) { settingsButton }
        if problem != .server(.refusedToken) { Button("Try again") { sync.tryJoining() } }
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

  private func addressRow(_ connection: Connection) -> some View {
    NavigationLink {
      AddressView(sync: sync, addresses: connection.addresses)
    } label: {
      LabeledContent("Address") {
        Text(connection.address.absoluteString).foregroundStyle(.caption)
      }
    }
  }

  /// The app's own page, which lists the permissions it has asked for.
  private var settingsButton: some View {
    Button("Open the Settings app") {
      if let url = URL(string: UIApplication.openSettingsURLString) { openURL(url) }
    }
  }

  @ViewBuilder private func connected(_ connection: Connection) -> some View {
    Section {
      addressRow(connection)
      LabeledContent("Stores") { Text(stores).foregroundStyle(.caption) }
    } header: {
      Text("Server").foregroundStyle(.caption)
    } footer: {
      if let trouble = sync.trouble {
        Text(trouble.advice(sync.absence)).foregroundStyle(.caption)
      }
    }
    if sync.absence == .notAllowed { Section { settingsButton } }
    Section {
      Button("Disconnect", role: .destructive) { isAskingToDisconnect = true }
        .confirmationDialog(
          "Disconnect from the server?", isPresented: $isAskingToDisconnect,
          titleVisibility: .visible
        ) {
          Button("Disconnect", role: .destructive) {
            if !sync.disconnect() {
              problem = Problem(text: "The connection couldn't be removed. Try again.")
            }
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

extension ConnectionError {
  var advice: LocalizedStringKey {
    switch self {
    case .notACode: "That isn't a Kitchen ERP connection code."
    case .newerVersion: "This code is from a newer server. Update the app first."
    case .thisDevice:
      "This code holds an address that only works on the server itself. In Connect a phone, change the address to the server's name or number on your home network, then make a new code."
    case .notPrivate:
      "The server's address is outside your home network and isn't encrypted. Use an https address."
    }
  }
}

extension SyncModel.Joining.Problem {
  var advice: LocalizedStringKey {
    switch self {
    case .absent(let absence): absence.advice
    case .server(.refusedToken): "The server no longer accepts this code. Make a new one."
    case .server(.unwell): "The server answered with an error. Try again in a moment."
    case .server(.unknownPhone):
      "A Kitchen ERP server answered, but it doesn't know this phone's code. Make a new one."
    case .server(let trouble): trouble.advice(nil)
    case .notKept: "The connection couldn't be kept on this phone. Try again."
    }
  }
}

extension Absence {
  var advice: LocalizedStringKey {
    switch self {
    case .noWiFi: "This phone isn't on Wi-Fi. Join your home network, then try again."
    case .notAllowed:
      "iOS is keeping Receipts off your local network. Turn on Local Network for Receipts in the Settings app."
    case .nameNotFound:
      "No server by that name was found. Check that the phone is on your home Wi-Fi and the server is on."
    case .noAnswer:
      "Nothing answered at the server's address. Check that the phone is on your home Wi-Fi and the server is running."
    }
  }
}

extension ServerTrouble {
  /// A few words for the list. Being out is normal, so it isn't shown as a fault.
  func summary(_ absence: Absence?) -> LocalizedStringKey {
    switch self {
    case .unreachable: absence == .notAllowed ? "Local Network is off" : "Waiting for home"
    case .stranger: "Not your server"
    case .refusedToken, .unknownPhone: "Connect again to send"
    case .unwell: "The server had a problem"
    }
  }

  func advice(_ absence: Absence?) -> LocalizedStringKey {
    switch self {
    case .unreachable: (absence ?? .noAnswer).advice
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
