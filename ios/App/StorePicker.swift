import CaptureKit
import SwiftUI

/// Chooses a receipt's store from those used lately, or by typing a name.
struct StorePicker: View {
  let recent: [StoreChoice]
  @Binding var choice: StoreChoice?

  @State private var typed = ""
  @Environment(\.dismiss) private var dismiss

  private var name: String { typed.trimmingCharacters(in: .whitespacesAndNewlines) }

  var body: some View {
    List {
      Section {
        TextField("Store name", text: $typed)
          .textInputAutocapitalization(.words)
          .submitLabel(.done)
          .onSubmit(useTyped)
        if !name.isEmpty {
          Button("Use “\(name)”", action: useTyped)
        }
      }
      if !matches.isEmpty {
        Section {
          ForEach(matches, id: \.name) { store in
            row(store.name, isChosen: store.name == choice?.name) {
              choose(StoreChoice(id: store.id, name: store.name, source: .person))
            }
          }
        } header: {
          Text("Recent").foregroundStyle(.caption)
        }
      }
      Section {
        row("Unknown store", isChosen: choice == nil) { choose(nil) }
      }
    }
    .navigationTitle("Store")
    .navigationBarTitleDisplayMode(.inline)
  }

  private var matches: [StoreChoice] {
    name.isEmpty ? recent : recent.filter { $0.name.localizedStandardContains(name) }
  }

  private func row(_ title: String, isChosen: Bool, action: @escaping () -> Void) -> some View {
    Button(action: action) {
      HStack {
        Text(title).foregroundStyle(.primary)
        Spacer()
        if isChosen { Image(systemName: "checkmark").foregroundStyle(.tint) }
      }
      .contentShape(.rect)
    }
    .buttonStyle(.plain)
    .accessibilityAddTraits(isChosen ? .isSelected : [])
  }

  private func useTyped() {
    guard !name.isEmpty else { return }
    // A name typed again is the same store, with whatever is already known of it.
    let known = recent.first { $0.name.localizedCaseInsensitiveCompare(name) == .orderedSame }
    choose(StoreChoice(id: known?.id, name: known?.name ?? name, source: .person))
  }

  private func choose(_ store: StoreChoice?) {
    choice = store
    dismiss()
  }
}
