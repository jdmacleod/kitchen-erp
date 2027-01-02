import CaptureKit
import SwiftUI

/// One recipe: what goes in, then what to do.
struct RecipeView: View {
  let model: RecipesModel
  let id: UUID

  var body: some View {
    if let recipe = model.book?[id] {
      page(recipe)
    } else {
      ContentUnavailableView {
        Label("This recipe isn't here any more", systemImage: "book")
      } description: {
        Text("It was changed or removed on your server.").foregroundStyle(.caption)
      }
    }
  }

  private func page(_ recipe: Recipe) -> some View {
    List {
      Section { RecipeHeader(recipe: recipe) }
      ForEach(Self.groups(recipe.lines)) { group in
        Section {
          ForEach(group.lines) { line in
            if let other = line.refRecipeId, model.book?[other] != nil {
              NavigationLink(value: other) { LineRow(line: line) }
            } else {
              LineRow(line: line)
            }
          }
        } header: {
          SectionTitle(group.name.map { "\($0) ingredients" } ?? "Ingredients")
        }
      }
      if let body = recipe.body {
        ForEach(Array(body.enumerated()), id: \.offset) { _, section in
          Section {
            ForEach(section.numbered) { StepRow(step: $0) }
          } header: {
            SectionTitle(section.name ?? "Steps")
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

  private struct Group: Identifiable {
    let id: Int
    let name: String?
    var lines: [RecipeLine]
  }

  /// Lines by section, in the recipe's own order.
  private static func groups(_ lines: [RecipeLine]) -> [Group] {
    lines.reduce(into: []) { groups, line in
      if groups.last?.name == line.section, !groups.isEmpty {
        groups[groups.count - 1].lines.append(line)
      } else {
        groups.append(Group(id: line.seq, name: line.section, lines: [line]))
      }
    }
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
      if !facts.isEmpty {
        Text(facts.joined(separator: " · ")).font(.subheadline).foregroundStyle(.caption)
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

  private var facts: [String] {
    [
      recipe.serves.map { String(localized: "Serves \($0)") },
      recipe.makesWords.map { String(localized: "Makes \($0)") }, recipe.time,
    ].compactMap(\.self)
  }
}

private struct LineRow: View {
  let line: RecipeLine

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
    var name = AttributedString(line.rawName)
    name.inlinePresentationIntent = .stronglyEmphasized
    return line.amount.isEmpty ? name : AttributedString("\(line.amount) ") + name
  }
}

private struct StepRow: View {
  let step: Step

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
        text += Self.strong(name)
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
