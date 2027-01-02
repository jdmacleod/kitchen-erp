import CaptureKit
import SwiftUI

/// Where the phone looks for the server, and a way to correct it.
struct AddressView: View {
  let sync: SyncModel
  let addresses: [URL]

  @State private var typed = ""
  @State private var isChecking = false
  @State private var problem: LocalizedStringKey?
  @Environment(\.dismiss) private var dismiss

  var body: some View {
    Form {
      Section {
        TextField("Address", text: $typed)
          .keyboardType(.URL)
          .textContentType(.URL)
          .textInputAutocapitalization(.never)
          .autocorrectionDisabled()
          .submitLabel(.done)
          .onSubmit(save)
        if let problem {
          Label {
            Text(problem)
          } icon: {
            Image(systemName: "exclamationmark.triangle").foregroundStyle(.caption)
          }
        }
      } footer: {
        Text(
          "The server's name or number on your home network, such as kitchen.local:8080. Your receipts and this phone's access stay as they are."
        )
        .foregroundStyle(.caption)
      }
      if addresses.count > 1 {
        Section {
          ForEach(addresses.dropFirst(), id: \.self) { Text($0.absoluteString) }
        } header: {
          Text("Also tried").foregroundStyle(.caption)
        }
      }
    }
    .navigationTitle("Server address")
    .navigationBarTitleDisplayMode(.inline)
    .toolbar {
      ToolbarItem(placement: .confirmationAction) {
        if isChecking {
          ProgressView().accessibilityLabel("Checking the address")
        } else {
          Button("Save", action: save).disabled(typed.isEmpty)
        }
      }
    }
    .onAppear { if typed.isEmpty { typed = addresses.first?.absoluteString ?? "" } }
  }

  private func save() {
    guard !isChecking else { return }
    guard typed != addresses.first?.absoluteString else { return dismiss() }
    isChecking = true
    problem = nil
    Task {
      defer { isChecking = false }
      do throws(SyncModel.MoveProblem) {
        try await sync.move(to: typed)
        dismiss()
      } catch { problem = error.advice }
    }
  }
}

extension SyncModel.MoveProblem {
  var advice: LocalizedStringKey {
    switch self {
    case .address(.thisDevice):
      "That address means this phone itself. Use the server's name or number on your home network."
    case .address(.notPrivate):
      "That address is outside your home network and isn't encrypted. Use an https address."
    case .address: "That isn't a server's address. It looks like kitchen.local:8080."
    case .server(let problem): problem.advice
    }
  }
}
