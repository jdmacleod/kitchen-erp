import SwiftUI

/// Offers "New store" on the save screen when no known one fits, and says what it sends: the
/// one time where the phone is leaves it (docs/spec/19, 6D).
struct NewStoreSection: View {
  let isChosen: Bool
  let hasPlace: Bool
  let grant: Grant
  let isBusy: Bool
  let make: () -> Void

  var body: some View {
    Section {
      if !isChosen {
        Button("New store", systemImage: "plus", action: make).disabled(isBusy)
      }
    } footer: {
      Text(isChosen ? afterwards : beforehand).foregroundStyle(.caption)
    }
  }

  private var beforehand: LocalizedStringKey {
    switch grant {
    case .on:
      "For a store you don't have yet. Where you are goes to your server with this receipt, to put the store on the map."
    case .notAsked:
      "For a store you don't have yet. iOS will ask for your location, which goes to your server with this receipt to put the store on the map."
    default:
      "For a store you don't have yet. Location is off, so you will place it on the map later."
    }
  }

  private var afterwards: LocalizedStringKey {
    hasPlace
      ? "The server reads the name from the receipt and asks you to add the store. Where you are is sent with it."
      : "The server reads the name from the receipt and asks you to add the store and place it on the map."
  }
}
