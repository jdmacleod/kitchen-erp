import CaptureKit
import SwiftUI

/// What goes along when a recipe is shared, and then the iPhone's own share sheet.
struct ShareView: View {
  let recipe: SharedRecipe

  enum Form: Hashable {
    case message
    case page
  }

  @State private var form = Form.message
  @State private var wantsToBuy = false
  @State private var page: URL?
  @Environment(\.dismiss) private var dismiss

  var body: some View {
    NavigationStack {
      SwiftUI.Form {
        if !recipe.privateTitles.isEmpty {
          Label {
            Text(
              "\(recipe.privateTitles.formatted(.list(type: .and))): from your private folder. Whoever gets this can read it."
            )
          } icon: {
            Image(systemName: "lock").foregroundStyle(.caption)
          }
        }
        Section {
          Picker("Send it", selection: $form) {
            Text("As a message").tag(Form.message)
            Text("As a page").tag(Form.page)
          }
          .pickerStyle(.inline)
          .labelsHidden()
        } footer: {
          Text("A page is a PDF, to print or keep.").foregroundStyle(.caption)
        }
        if !recipe.toBuy.isEmpty {
          Section {
            Toggle("Say what to buy", isOn: $wantsToBuy)
          } footer: {
            Text("Adds \u{201C}We need \(recipe.toBuy.formatted(.list(type: .and))).\u{201D}")
              .foregroundStyle(.caption)
          }
        }
        if !gaps.isEmpty {
          Section {
            ForEach(gaps, id: \.self) { Text($0).foregroundStyle(.caption) }
          }
        }
      }
      .navigationTitle("Share this recipe")
      .navigationBarTitleDisplayMode(.inline)
      .toolbar {
        ToolbarItem(placement: .cancellationAction) { Button("Cancel") { dismiss() } }
      }
      .safeAreaInset(edge: .bottom) { shareButton.padding().background(.bar) }
    }
    .presentationDetents([.medium, .large])
    .onChange(of: [form == .page, wantsToBuy], initial: true) { makePage() }
  }

  private var gaps: [String] {
    var gaps: [String] = []
    if recipe.isMissingSteps {
      gaps.append("The steps aren't on this phone yet, so only the ingredients go along.")
    }
    if !recipe.left.isEmpty {
      let names = recipe.left.formatted(.list(type: .and))
      gaps.append("Uses \(names), which this phone doesn't have, so that can't go along.")
    }
    return gaps
  }

  @ViewBuilder private var shareButton: some View {
    switch form {
    case .message:
      ShareLink(item: recipe.text(askingFor: wantsToBuy), subject: Text(recipe.title)) {
        label
      }
      .buttonStyle(.borderedProminent)
    case .page:
      if let page {
        ShareLink(item: page, subject: Text(recipe.title)) { label }
          .buttonStyle(.borderedProminent)
      } else {
        Text("The page couldn't be made. Free up some space, or send a message.")
      }
    }
  }

  private var label: some View {
    Label("Share", systemImage: "square.and.arrow.up").foregroundStyle(.onAccent)
      .frame(maxWidth: .infinity, minHeight: 36)
  }

  /// The page is a file while it is shared. The one before it goes when the next is made.
  private func makePage() {
    guard form == .page else { return }
    page = try? SharedPage.write(RecipePage.pdf(of: recipe, askingFor: wantsToBuy), recipe.title)
  }
}

/// Where a shared page waits for the app that takes it. Cleared when the app opens.
enum SharedPage {
  private static let folder = URL.temporaryDirectory.appending(path: "shared-recipe")

  static func write(_ page: Data?, _ title: String) throws -> URL? {
    clear()
    guard let page else { return nil }
    try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
    let file = folder.appending(path: RecipePage.fileName(for: title))
    try page.write(to: file)
    return file
  }

  static func clear() { try? FileManager.default.removeItem(at: folder) }
}
