import CaptureKit
import SwiftUI

/// Chooses a receipt's store: the nearest, then those used lately, then all of them. A
/// name that is none of these can be typed.
struct StorePicker: View {
  let nearest: [NearbyStore]
  let recent: [StoreChoice]
  let all: [Store]
  @Binding var choice: StoreChoice?
  /// Makes a store that is none of these, with the name typed here, if any.
  let makeNew: (String) -> Void

  @State private var typed = ""
  @Environment(\.dismiss) private var dismiss

  private var name: String { typed.trimmingCharacters(in: .whitespacesAndNewlines) }

  var body: some View {
    List {
      Section {
        TextField(all.isEmpty ? "Store name" : "Search, or type a name", text: $typed)
          .textInputAutocapitalization(.words)
          .submitLabel(.done)
          .onSubmit(useTyped)
        if !name.isEmpty {
          Button("Use “\(name)”", action: useTyped)
        }
        Button(name.isEmpty ? "New store" : "New store “\(name)”", systemImage: "plus") {
          makeNew(name)
          dismiss()
        }
      } footer: {
        Text("A new store is added on your server, once you have checked it there.")
          .foregroundStyle(.caption)
      }
      section("Nearest", nearest.map { ($0.store.choice(.person), $0.distance) })
      section("Recent", otherRecent.map { ($0, nil) })
      section("All stores", everyStore.map { ($0, nil) })
      Section {
        row("Unknown store", isChosen: choice == nil) { choose(nil) }
      }
    }
    .navigationTitle("Store")
    .navigationBarTitleDisplayMode(.inline)
  }

  /// Without those already listed as nearest.
  private var otherRecent: [StoreChoice] {
    recent.filter { store in
      !nearest.contains { $0.store.choice(.person).isSamePlace(as: store) }
    }
  }

  private var everyStore: [StoreChoice] {
    all.sorted {
      let byName = $0.vendorName.localizedStandardCompare($1.vendorName)
      guard byName == .orderedSame else { return byName == .orderedAscending }
      return $0.locationName.localizedStandardCompare($1.locationName) == .orderedAscending
    }
    .map { $0.choice(.person) }
  }

  @ViewBuilder
  private func section(
    _ title: LocalizedStringKey, _ stores: [(choice: StoreChoice, distance: Double?)]
  ) -> some View {
    let matches = stores.filter { matches($0.choice) }
    if !matches.isEmpty {
      Section {
        ForEach(matches.indices, id: \.self) { index in
          let store = matches[index].choice
          row(
            store.name, detail: detail(store, matches[index].distance),
            isChosen: choice?.isSamePlace(as: store) ?? false
          ) {
            // Tapping the suggested store confirms it.
            choose(store)
          }
        }
      } header: {
        Text(title).foregroundStyle(.caption)
      }
    }
  }

  private func matches(_ store: StoreChoice) -> Bool {
    name.isEmpty || store.name.localizedStandardContains(name)
      || store.location?.localizedStandardContains(name) ?? false
  }

  private func detail(_ store: StoreChoice, _ distance: Double?) -> String? {
    let away = distance.map {
      Measurement(value: $0, unit: UnitLength.meters)
        .formatted(.measurement(width: .abbreviated, usage: .road))
    }
    let parts = [store.location, away].compactMap(\.self)
    return parts.isEmpty ? nil : parts.joined(separator: " · ")
  }

  private func row(
    _ title: String, detail: String? = nil, isChosen: Bool, action: @escaping () -> Void
  ) -> some View {
    Button(action: action) {
      HStack {
        VStack(alignment: .leading) {
          Text(title).foregroundStyle(.primary)
          if let detail { Text(detail).font(.subheadline).foregroundStyle(.caption) }
        }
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
    // The name of a store that is already known is that store, unless it has several.
    let same = (recent + everyStore).filter {
      $0.name.localizedCaseInsensitiveCompare(name) == .orderedSame
    }
    let known = same.first.flatMap { first in
      same.allSatisfy(first.isSamePlace) ? first : nil
    }
    choose(known ?? StoreChoice(id: nil, name: name, source: .person))
  }

  private func choose(_ store: StoreChoice?) {
    choice = store
    choice?.source = .person
    dismiss()
  }
}
