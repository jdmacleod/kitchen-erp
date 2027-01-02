import CaptureKit
import SwiftUI

/// One receipt: its image, store and date. Shown after a scan, and from the list.
struct ReceiptEditor: View {
  let model: ShelfModel
  let receipt: Receipt
  /// The scan is already kept. This only decides what the buttons say.
  let isNew: Bool

  @State private var store: StoreChoice?
  @State private var date: Date
  @State private var image = ImageState.loading
  @State private var isAskingToDelete = false
  @State private var failure: LocalizedStringKey?
  @State private var suggestion = Suggestion.notAsked
  /// A store made here, kept only if the receipt is saved under it.
  @State private var newStore: NewStore?
  @State private var newName = ""
  @State private var isMakingStore = false
  @Environment(\.dismiss) private var dismiss
  @Environment(\.dynamicTypeSize) private var textSize

  private enum Suggestion {
    case notAsked
    case looking
    case done
  }

  private enum ImageState {
    case loading
    case shown([CGImage])
    case unreadable
  }

  init(model: ShelfModel, receipt: Receipt, isNew: Bool) {
    self.model = model
    self.receipt = receipt
    self.isNew = isNew
    _store = State(initialValue: receipt.store)
    _date = State(
      initialValue: ReceiptName.date(ofDay: receipt.day, in: .current) ?? receipt.scannedAt)
  }

  var body: some View {
    NavigationStack {
      Form {
        Section {
          storeField
          if isNewStoreChosen {
            TextField("Store name, if you like", text: $newName)
              .textInputAutocapitalization(.words)
          }
          DatePicker("Date", selection: $date, in: ...Date.now, displayedComponents: .date)
        }
        if isNew {
          suggestionSection
          if isNewStoreChosen || store == nil && suggestion != .looking {
            NewStoreSection(
              isChosen: isNewStoreChosen, hasPlace: newStore?.place != nil,
              grant: model.locationGrant, isBusy: isMakingStore
            ) { makeNewStore() }
          }
        } else {
          stateSection
        }
        Section {
          picture
        } footer: {
          if receipt.pageCount > 1 {
            Text("\(receipt.pageCount) pages, joined in the order you scanned them")
          }
        }
        Section {
          Button("Delete receipt", role: .destructive) { isAskingToDelete = true }
            .disabled(model.sync.sending == receipt.id)
            .confirmationDialog(
              "Delete this receipt?", isPresented: $isAskingToDelete, titleVisibility: .visible
            ) {
              Button("Delete receipt", role: .destructive) { delete() }
            } message: {
              Text(
                now.state == .onServer
                  ? "This removes it from the phone. The server keeps its copy."
                  : "It is only on this phone, so it can't be recovered.")
            }
        }
      }
      .navigationTitle(isNew ? "New receipt" : "Receipt")
      .navigationBarTitleDisplayMode(.inline)
      .toolbar {
        if !isNew {
          ToolbarItem(placement: .cancellationAction) { Button("Cancel") { dismiss() } }
        }
        ToolbarItem(placement: .confirmationAction) {
          Button {
            save()
          } label: {
            Text("Save").foregroundStyle(.onAccent)
          }
          .buttonStyle(.borderedProminent)
          .disabled(isMakingStore)
        }
      }
      .alert(
        failure ?? "",
        isPresented: Binding {
          failure != nil
        } set: { _ in
          failure = nil
        }
      ) {
        Button("OK", role: .cancel) {}
      } message: {
        Text(
          "The receipt is still on this phone as it was. Free up space if the phone is full, then try again."
        )
      }
    }
    .task {
      let strips = await model.preview(of: receipt)
      image = strips.isEmpty ? .unreadable : .shown(strips)
    }
  }

  /// Once the server has the receipt, its store is changed there.
  private var isStoreFixed: Bool {
    now.state == .onServer || model.sync.sending == receipt.id
  }

  private var now: Receipt { model.current(receipt) }

  @ViewBuilder private var storeField: some View {
    if isStoreFixed {
      storeLabel
    } else {
      NavigationLink {
        StorePicker(
          nearest: isNew ? model.nearby.nearest : [], recent: model.shelf.recentStores,
          all: model.stores, choice: $store, makeNew: makeNewStore)
      } label: {
        storeLabel
      }
    }
  }

  private var storeLabel: some View {
    LabeledContent("Store") {
      VStack(alignment: textSize.isAccessibilitySize ? .leading : .trailing) {
        Text(isNewStoreChosen ? "New store" : store?.name ?? "Unknown store")
        if !isNewStoreChosen, let location = store?.location { Text(location).font(.footnote) }
        if isNew, store?.source == .nearby { Text("Suggested from where you are").font(.footnote) }
      }
      .foregroundStyle(.caption)
    }
  }

  /// Asks for the location here, where the store it would suggest is missing.
  @ViewBuilder private var suggestionSection: some View {
    switch suggestion {
    case .notAsked:
      if model.canOfferSuggestions, store == nil {
        Section {
          Button("Suggest stores from where you are", systemImage: "location") { suggest() }
        } footer: {
          Text(
            "iOS will ask for your location. It is compared with your stores on this phone, and stays here unless you add a new store."
          )
          .foregroundStyle(.caption)
        }
      }
    case .looking:
      Section {
        LabeledContent("Looking for stores nearby") { ProgressView() }
          .accessibilityElement(children: .combine)
      }
    case .done:
      if store == nil, model.locationGrant == .on {
        Section {
          Text("No single store is clearly where you are. Choose one above.")
            .foregroundStyle(.caption)
        }
      }
    }
  }

  private func suggest() {
    suggestion = .looking
    Task {
      await model.suggestStores()
      if store == nil { store = model.nearby.suggested?.choice(.nearby) }
      suggestion = .done
    }
  }

  /// The store made here is still the one chosen.
  private var isNewStoreChosen: Bool { newStore != nil && store?.newStore == newStore?.id }

  private func makeNewStore(_ name: String = "") {
    guard !isMakingStore else { return }
    isMakingStore = true
    newName = name
    Task {
      let made = await model.makeNewStore(for: receipt)
      newStore = made
      store = made.choice
      isMakingStore = false
    }
  }

  @ViewBuilder private var stateSection: some View {
    Section {
      Text(now.state.words(isSending: model.sync.sending == receipt.id))
      if case .needsAttention(let reason) = now.state {
        Text(reason.advice)
        Button("Try again") { Task { await model.tryAgain(receipt) } }
      }
    } footer: {
      if now.state == .onServer {
        Text(
          now.isStoreDropped
            ? "The server has this receipt, but didn't take this store for it. Open it on the server to check the store."
            : "To change its store now, open it on the server. This phone's copy is removed after 30 days."
        ).foregroundStyle(.caption)
      }
    }
  }

  @ViewBuilder private var picture: some View {
    switch image {
    case .loading:
      ProgressView().frame(maxWidth: .infinity, minHeight: 200)
    case .shown(let strips):
      VStack(spacing: 0) {
        ForEach(strips.indices, id: \.self) {
          Image(decorative: strips[$0], scale: 1).resizable().scaledToFit()
        }
      }
      .frame(maxWidth: .infinity)
      .listRowInsets(EdgeInsets())
      .accessibilityElement()
      .accessibilityLabel("Scanned receipt")
      .accessibilityAddTraits(.isImage)
    case .unreadable:
      Label("The image can't be shown", systemImage: "exclamationmark.triangle")
    }
  }

  private func save() {
    Task {
      let day = ReceiptName.day(of: date, in: .current)
      var new = isNewStoreChosen ? newStore : nil
      new?.call(newName)
      if await model.refile(receipt, day: day, store: new?.choice ?? store, new: new) {
        dismiss()
      } else {
        failure = "The changes weren't saved"
      }
    }
  }

  private func delete() {
    Task {
      if await model.delete(receipt) { dismiss() } else { failure = "The receipt wasn't deleted" }
    }
  }
}
