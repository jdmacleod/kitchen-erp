import CaptureKit
import SwiftUI

/// Every recipe the phone carries, to find one with or without a signal.
struct RecipesView: View {
  let model: RecipesModel
  let sync: SyncModel

  @State private var text = ""
  @State private var folder: String?
  @State private var tag: String?
  @State private var opened: [UUID] = []

  var body: some View {
    NavigationStack(path: $opened) {
      content
        .navigationTitle("Recipes")
        .navigationDestination(for: UUID.self) { RecipeView(model: model, sync: sync, id: $0) }
    }
    // One that went at a sync takes its filter with it.
    .onChange(of: model.book) { _, book in
      if let folder, book?.folders.contains(folder) != true { self.folder = nil }
      if let tag, book?.tags.contains(tag) != true { self.tag = nil }
    }
  }

  @ViewBuilder private var content: some View {
    if let book = model.book, !book.recipes.isEmpty {
      list(book)
    } else if model.isLoaded {
      NoRecipes(model: model, sync: sync)
    } else {
      ProgressView()
    }
  }

  private func list(_ book: RecipeBook) -> some View {
    let found = book.search(text, in: folder, tagged: tag)
    return List {
      if folder != nil || tag != nil { filterRow }
      Section {
        ForEach(found) { recipe in
          NavigationLink(value: recipe.id) { RecipeRow(recipe: recipe) }
        }
      } header: {
        if !found.isEmpty {
          Text("^[\(found.count) recipe](inflect: true)").textCase(nil).foregroundStyle(.caption)
        }
      } footer: {
        if let moment = model.checkedAt { CopyAge(moment: moment) }
      }
    }
    .overlay {
      if found.isEmpty {
        ContentUnavailableView {
          Label("No recipes found", systemImage: "magnifyingglass")
        } description: {
          Text("Search looks at titles, ingredients and tags.").foregroundStyle(.caption)
        }
        .allowsHitTesting(false)
      }
    }
    // Always in view: looking for one is what this screen is mostly for.
    .searchable(
      text: $text, placement: .navigationBarDrawer(displayMode: .always),
      prompt: "Title, ingredient or tag"
    )
    .refreshable { await sync.sync() }
    .toolbar {
      if !book.folders.isEmpty || !book.tags.isEmpty {
        ToolbarItem(placement: .topBarTrailing) { filterMenu(book) }
      }
    }
  }

  private var filterRow: some View {
    Button {
      (folder, tag) = (nil, nil)
    } label: {
      HStack {
        Text([folder, tag].compactMap(\.self).joined(separator: ", "))
          .foregroundStyle(Color.primary)
        Spacer()
        Text("Show all")
      }
    }
    .accessibilityHint("Shows every recipe")
  }

  private func filterMenu(_ book: RecipeBook) -> some View {
    Menu("Filter", systemImage: "line.3.horizontal.decrease") {
      if !book.folders.isEmpty {
        Picker("Folder", selection: $folder) {
          Text("All folders").tag(String?.none)
          ForEach(book.folders, id: \.self) { Text($0).tag(String?.some($0)) }
        }
        .pickerStyle(.menu)
      }
      if !book.tags.isEmpty {
        Picker("Tag", selection: $tag) {
          Text("All tags").tag(String?.none)
          ForEach(book.tags, id: \.self) { Text($0).tag(String?.some($0)) }
        }
        .pickerStyle(.menu)
      }
    }
  }
}

/// How old the answer is, wherever one depends on the copy.
struct CopyAge: View {
  let moment: Date

  var body: some View {
    Text("Last checked with your server \(moment, format: .relative(presentation: .named)).")
      .foregroundStyle(.caption)
  }
}

private struct RecipeRow: View {
  let recipe: Recipe

  var body: some View {
    VStack(alignment: .leading, spacing: 2) {
      Text(recipe.title).font(.headline)
      if !facts.isEmpty {
        Text(facts.joined(separator: " · ")).font(.subheadline).foregroundStyle(.caption)
      }
    }
    .accessibilityElement(children: .combine)
  }

  private var facts: [String] { [recipe.folder, recipe.time].compactMap(\.self) }
}

/// Why there are none, and the one thing to do about it.
private struct NoRecipes: View {
  let model: RecipesModel
  let sync: SyncModel

  @State private var isConnecting = false

  var body: some View {
    ContentUnavailableView {
      Label(title, systemImage: model.isUnreadable ? "exclamationmark.triangle" : "book")
    } description: {
      Text(advice).foregroundStyle(.caption)
    } actions: {
      if model.isUnreadable {
        Button("Try again") { Task { await model.load() } }
      } else if sync.isSyncing {
        ProgressView().accessibilityLabel("Syncing")
      } else if sync.connection != nil {
        Button("Check again") { Task { await sync.sync() } }
      } else {
        Button {
          isConnecting = true
        } label: {
          Text("Connect to your server").frame(minHeight: 44).contentShape(.rect)
        }
      }
    }
    .sheet(isPresented: $isConnecting) { ConnectView(sync: sync) }
  }

  private var title: LocalizedStringKey {
    model.isUnreadable ? "Can't open your recipes" : "No recipes yet"
  }

  private var advice: LocalizedStringKey {
    if model.isUnreadable { return "Unlock the phone, then try again." }
    guard sync.connection != nil else {
      return "Once connected, your recipes come along and can be read without a signal."
    }
    if model.book != nil { return "Your server has no recipes yet. They appear here once it does." }
    if let trouble = sync.trouble { return trouble.advice(sync.absence) }
    return switch sync.kitchenAccess {
    case .notAllowed:
      "This phone may only send receipts. On your server, open Settings, then API tokens, and choose Allow recipes beside this phone."
    case .notOffered: "Your server needs an update before it can send recipes."
    case .allowed, nil: "They arrive the next time this phone reaches your server."
    }
  }
}

/// Connecting, for someone who came for the recipes.
private struct ConnectView: View {
  let sync: SyncModel

  @State private var wantsScan = false
  @Environment(\.dismiss) private var dismiss

  var body: some View {
    NavigationStack {
      Form {
        ServerSections(sync: sync, storeCount: nil) { wantsScan = true }
      }
      .scansServerCode($wantsScan, into: sync)
      .navigationTitle("Connect")
      .navigationBarTitleDisplayMode(.inline)
      .toolbar {
        ToolbarItem(placement: .confirmationAction) { Button("Done") { dismiss() } }
      }
    }
  }
}
