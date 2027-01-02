import CaptureKit
import SwiftUI

/// One recipe: what goes in, then what to do.
struct RecipeView: View {
  let model: RecipesModel
  let sync: SyncModel
  let id: UUID

  @State private var isSharing = false

  var body: some View {
    if let book = model.book, let recipe = book[id] {
      page(recipe, book)
        .toolbar {
          ToolbarItem(placement: .topBarTrailing) {
            Button("Share this recipe", systemImage: "square.and.arrow.up") { isSharing = true }
          }
        }
        .sheet(isPresented: $isSharing) {
          ShareView(recipe: SharedRecipe(recipe, in: book, server: sync.connection))
        }
    } else {
      ContentUnavailableView {
        Label("This recipe isn't here any more", systemImage: "book")
      } description: {
        Text("It was changed or removed on your server.").foregroundStyle(.caption)
      }
    }
  }

  private func page(_ recipe: Recipe, _ book: RecipeBook) -> some View {
    List {
      Section { RecipeHeader(recipe: recipe) }
      ForEach(recipe.groups) { group in
        Section {
          ForEach(group.lines) { line in
            let row = LineRow(line: line, name: book.name(of: line))
            if let other = line.refRecipeId, book[other] != nil {
              NavigationLink(value: other) { row }
            } else {
              row
            }
          }
        } header: {
          SectionTitle(group.title)
        }
      }
      if let body = recipe.body {
        ForEach(Array(body.enumerated()), id: \.offset) { _, section in
          Section {
            ForEach(section.numbered) { step in
              StepRow(step: step) { book.name($0, in: recipe) }
            }
          } header: {
            SectionTitle(section.title)
          }
        }
      } else {
        Section {
          Text("The steps aren't on your server yet. They arrive once it reads this recipe again.")
            .foregroundStyle(.caption)
        }
      }
    }
    .navigationTitle(recipe.title)
    .navigationBarTitleDisplayMode(.inline)
  }
}

private struct SectionTitle: View {
  let text: String

  init(_ text: String) { self.text = text }

  var body: some View {
    Text(text).font(.headline).foregroundStyle(Color.primary).textCase(nil)
  }
}

private struct RecipeHeader: View {
  let recipe: Recipe

  var body: some View {
    VStack(alignment: .leading, spacing: 6) {
      Text(recipe.title).font(.title2.bold()).accessibilityAddTraits(.isHeader)
      if !recipe.facts.isEmpty {
        Text(recipe.facts.joined(separator: " · ")).font(.subheadline).foregroundStyle(.caption)
      }
      if let source = recipe.source {
        Text("From \(source)").font(.subheadline).foregroundStyle(.caption)
      }
    }
    if let page = recipe.page {
      Link(destination: page) {
        Label(page.host() ?? page.absoluteString, systemImage: "safari")
      }
      .accessibilityHint("Opens the recipe's web page")
    }
  }
}

private struct LineRow: View {
  let line: RecipeLine
  let name: String

  var body: some View {
    VStack(alignment: .leading, spacing: 2) {
      Text(words)
      if let note = line.note {
        Text(note).font(.subheadline).foregroundStyle(.caption)
      }
    }
    .accessibilityElement(children: .combine)
  }

  private var words: AttributedString {
    var name = AttributedString(name)
    name.inlinePresentationIntent = .stronglyEmphasized
    return line.amount.isEmpty ? name : AttributedString("\(line.amount) ") + name
  }
}

private struct StepRow: View {
  let step: Step
  /// A recipe used here goes by its title, not its file's name.
  let naming: (String) -> String

  /// Holds a number and a note's symbol alike, so that the words line up.
  @ScaledMetric private var margin = 22

  var body: some View {
    HStack(alignment: .firstTextBaseline, spacing: 12) {
      if let number = step.number {
        Text("\(number)").font(.headline).foregroundStyle(.caption).monospacedDigit()
          .frame(minWidth: margin, alignment: .leading)
          .accessibilityLabel("Step \(number)")
      } else {
        Image(systemName: "info.circle").foregroundStyle(.caption)
          .frame(minWidth: margin, alignment: .leading)
          .accessibilityLabel("Note")
      }
      Text(words).frame(maxWidth: .infinity, alignment: .leading)
    }
    .accessibilityElement(children: .combine)
  }

  private var words: AttributedString {
    step.parts.reduce(into: AttributedString()) { text, part in
      switch part {
      case .text(let words), .note(let words), .cookware(let words):
        text += AttributedString(words)
      case .ingredient(let name, let amount, let note, _):
        text += Self.strong(naming(name))
        if !amount.isEmpty { text += Self.quiet(" \(amount)") }
        if let note { text += Self.quiet(" (\(note))") }
      case .timer(let name, let amount):
        text += Self.strong([name, amount].compactMap(\.self).joined(separator: " "))
      }
    }
  }

  private static func quiet(_ words: String) -> AttributedString {
    var text = AttributedString(words)
    text.foregroundColor = .caption
    return text
  }

  private static func strong(_ words: String) -> AttributedString {
    var text = AttributedString(words)
    text.inlinePresentationIntent = .stronglyEmphasized
    return text
  }
}
