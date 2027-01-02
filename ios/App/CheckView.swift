import CaptureKit
import SwiftUI

/// Finds out why syncing doesn't work, and says the one thing to do about it.
struct CheckView: View {
  let sync: SyncModel

  @State private var check = ConnectionCheck()
  @State private var run = 0
  @State private var isCopied = false
  @Environment(\.scenePhase) private var phase

  var body: some View {
    Form {
      Section {
        ForEach(ConnectionCheck.Step.allCases, id: \.self) { step in
          CheckRow(title: step.title, outcome: check.outcome(of: step))
        }
      } footer: {
        Text("The check itself sends no receipts. Syncing may still send them.").foregroundStyle(
          .caption)
      }
      if check.isFinished {
        Section {
          Text(advice)
          if check.fault == .absent(.notAllowed) { SettingsAppButton() }
          if let addresses, check.fault?.isAboutAddress == true {
            NavigationLink("Change the server's address") {
              AddressView(sync: sync, addresses: addresses)
            }
          }
          Button("Check again") { run += 1 }
        } header: {
          Text(check.isGood ? "Everything works" : "What to do").foregroundStyle(.caption)
        }
        Section {
          Button(isCopied ? "Copied" : "Copy report") {
            UIPasteboard.general.string = check.report(build: BuildSection.line, at: .now)
            isCopied = true
          }
        } footer: {
          Text(
            "For asking someone for help. It leaves out your receipts, stores, server address and this phone's key."
          )
          .foregroundStyle(.caption)
        }
      }
    }
    .navigationTitle("Check connection")
    .navigationBarTitleDisplayMode(.inline)
    .task(id: run) { await start() }
    .onChange(of: phase) {
      // Perhaps from the Settings app, where it was sent to allow this.
      if phase == .active, check.fault == .absent(.notAllowed) { run += 1 }
    }
    .onDisappear { if check.isGood { sync.carryOn() } }
  }

  private var addresses: [URL]? { sync.checked?.addresses }

  private func start() async {
    guard let connection = sync.checked else { return }
    isCopied = false
    check = ConnectionCheck()
    let done = await ConnectionCheck.run(connection) {
      await SyncModel.absence(at: $0)
    } progress: { step in
      await MainActor.run { check = step }
    }
    guard !Task.isCancelled else { return }
    check = done
    AccessibilityNotification.Announcement(String(localized: done.summary)).post()
  }

  private var advice: LocalizedStringKey {
    switch check.fault {
    case nil: "The phone carries on with your server when you close this."
    case .absent(.noAnswer):
      "Nothing answered at the server's address. Check that the server is running and the phone is on your home Wi-Fi, not a guest network, with any VPN off."
    case .absent(let absence): absence.advice
    // A code that never connected has nothing to disconnect.
    case .server(let trouble) where sync.connection == nil:
      SyncModel.Joining.Problem.server(trouble).advice
    case .server(let trouble): trouble.advice(nil)
    }
  }
}

private struct CheckRow: View {
  let title: LocalizedStringKey
  let outcome: ConnectionCheck.Outcome

  var body: some View {
    HStack(alignment: .firstTextBaseline, spacing: 12) {
      Group {
        switch outcome {
        case .passed: Image(systemName: "checkmark.circle").foregroundStyle(.tint)
        case .running: ProgressView()
        case .failed: Image(systemName: "exclamationmark.triangle").foregroundStyle(.primary)
        case .notReached: Image(systemName: "circle.dotted").foregroundStyle(.caption)
        }
      }
      .accessibilityHidden(true)
      VStack(alignment: .leading, spacing: 2) {
        Text(title)
        Text(words).font(.subheadline).foregroundStyle(.caption)
      }
    }
    .accessibilityElement(children: .combine)
  }

  private var words: LocalizedStringKey {
    switch outcome {
    case .passed: "Yes"
    case .running: "Checking"
    case .failed: "No"
    case .notReached: "Not checked yet"
    }
  }
}

extension ConnectionCheck {
  fileprivate var summary: LocalizedStringResource {
    isGood ? "Everything works" : "The check found a problem"
  }
}

extension ConnectionCheck.Fault {
  /// A server that moved looks like any of these.
  fileprivate var isAboutAddress: Bool {
    switch self {
    case .absent(.nameNotFound), .absent(.noAnswer), .server(.stranger): true
    default: false
    }
  }
}

extension ConnectionCheck.Step {
  fileprivate var title: LocalizedStringKey {
    switch self {
    case .network: "This phone is on a network"
    case .permission: "Receipts may use the local network"
    case .answer: "Something answers at the server's address"
    case .identity: "It is a Kitchen ERP server"
    case .access: "It accepts this phone"
    case .stores: "The store list arrives"
    }
  }
}
