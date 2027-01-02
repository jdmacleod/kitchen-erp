import AVFoundation
import SwiftUI

/// What the person has said to one of iOS's questions.
enum Grant {
  case notAsked
  case on
  case off
  /// iOS won't say, as with the local network, and nothing has shown it yet.
  case unknown

  var words: LocalizedStringKey {
    switch self {
    case .notAsked: "Not asked yet"
    case .on: "On"
    case .off: "Off"
    case .unknown: "Not checked yet"
    }
  }

  static var camera: Grant {
    switch AVCaptureDevice.authorizationStatus(for: .video) {
    case .notDetermined: .notAsked
    case .authorized: .on
    default: .off
    }
  }
}

/// Everything iOS has been or will be asked for, what each is for, and where to change it.
/// The two that are only a convenience can be asked for here.
struct PermissionsSection: View {
  let model: ShelfModel

  var body: some View {
    Section {
      row("Camera", "To scan receipts and your server's code", model.cameraGrant)
      row("Local network", "To reach your server at home", model.sync.localNetwork)
      row(
        "Location",
        "To suggest a store when you scan. It leaves the phone only with a new store you add.",
        model.locationGrant)
      if model.canOfferSuggestions {
        Button("Suggest stores from where you are") { Task { await model.suggestStores() } }
      }
      row(
        "Count on the app's icon",
        "How many receipts are only on this phone. iOS calls this a notification.",
        model.badgeGrant)
      if model.badgeGrant == .notAsked {
        Button("Show the count on the icon") { Task { await model.showCount() } }
      }
      SettingsAppButton()
    } header: {
      Text("What Receipts can use").foregroundStyle(.caption)
    } footer: {
      Text("iOS asks about each one when you first need it.").foregroundStyle(.caption)
    }
    .task { await model.checkGrants() }
  }

  private func row(
    _ name: LocalizedStringKey, _ purpose: LocalizedStringKey, _ grant: Grant
  ) -> some View {
    VStack(alignment: .leading, spacing: 2) {
      LabeledContent(name) { Text(grant.words).foregroundStyle(.caption) }
      Text(purpose).font(.subheadline).foregroundStyle(.caption)
    }
    .accessibilityElement(children: .combine)
  }
}
