import Foundation

/// A recipe as it is sent to someone else (docs/spec/21, "Share this recipe"). It is the
/// whole recipe, readable without this app, and says nothing about the household: only what
/// is named here goes, so a field added to the copy later is never sent by accident.
public struct SharedRecipe: Equatable, Sendable {
  enum Kind: Equatable {
    case opening
    case title
    case facts
    case heading
    case ingredient
    case step(Int)
    case note
    case credit
  }

  struct Paragraph: Equatable {
    let kind: Kind
    let text: String
  }

  public let title: String
  /// The main recipe or those used inside it that are kept under `private/`, by title.
  public let privateTitles: [String]
  /// What to get for it, leaving out what is probably at home.
  public let toBuy: [String]
  /// Whether some recipe in it has no steps to send.
  public let isMissingSteps: Bool
  /// Recipes used inside it that the phone doesn't have, so they can't come along.
  public let left: [String]
  private let recipes: [Paragraph]

  /// `server` is the household's, whose addresses never go along.
  public init(_ recipe: Recipe, in book: RecipeBook, server: Connection? = nil) {
    let homes = Set((server?.addresses ?? []).compactMap { $0.host()?.lowercased() })
    let all = book.family(of: recipe)
    title = recipe.title
    privateTitles = all.filter(\.isPrivate).map(\.title)
    isMissingSteps = all.contains { $0.body == nil }
    toBuy = book.toBuy(for: recipe)
    left = all.flatMap { $0.lines.filter(book.isOutOfReach).map(book.name) }.uniqued()
    recipes = all.flatMap { Self.paragraphs(of: $0, in: book, homes) }
  }

  func paragraphs(askingFor wantsToBuy: Bool) -> [Paragraph] {
    guard wantsToBuy, !toBuy.isEmpty else { return recipes }
    let things = toBuy.formatted(.list(type: .and))
    return [Paragraph(kind: .opening, text: "Dinner tonight? We need \(things).")] + recipes
  }

  /// To read in a message.
  public func text(askingFor wantsToBuy: Bool = false) -> String {
    var text = ""
    var last: Kind?
    for paragraph in paragraphs(askingFor: wantsToBuy) {
      if let last { text += Self.hasGap(from: last, to: paragraph.kind) ? "\n\n" : "\n" }
      text += Self.mark(paragraph.kind) + paragraph.text
      last = paragraph.kind
    }
    return text
  }

  static func mark(_ kind: Kind) -> String {
    switch kind {
    case .ingredient: "• "
    case .step(let number): "\(number). "
    case .note: "Note: "
    default: ""
    }
  }

  private static func hasGap(from last: Kind, to next: Kind) -> Bool {
    switch (last, next) {
    case (.title, .facts), (.heading, _), (.ingredient, .ingredient), (.credit, .credit): false
    default: true
    }
  }

  private static func paragraphs(
    of recipe: Recipe, in book: RecipeBook, _ homes: Set<String>
  ) -> [Paragraph] {
    var all = [Paragraph(kind: .title, text: recipe.title)]
    if !recipe.facts.isEmpty {
      all.append(Paragraph(kind: .facts, text: recipe.facts.joined(separator: " · ")))
    }
    for group in recipe.groups {
      all.append(Paragraph(kind: .heading, text: group.title))
      all += group.lines.map { line in
        let words = [line.amount, book.name(of: line)].filter { !$0.isEmpty }
        let asides = [line.note, book.isOutOfReach(line) ? "its recipe isn't here" : nil]
        return Paragraph(kind: .ingredient, text: words.joined(separator: " ") + aside(asides))
      }
    }
    for section in recipe.body ?? [] where !section.steps.isEmpty {
      all.append(Paragraph(kind: .heading, text: section.title))
      all += section.numbered.map { step in
        let words = step.parts.map { words(of: $0, in: recipe, book) }.joined()
          .split(whereSeparator: \.isWhitespace).joined(separator: " ")
        return Paragraph(kind: step.number.map(Kind.step) ?? .note, text: words)
      }
    }
    if recipe.body == nil {
      all.append(Paragraph(kind: .note, text: "The steps aren't included."))
    }
    if let source = recipe.source, !isPlace(source, homes) {
      all.append(Paragraph(kind: .credit, text: "From \(source)"))
    }
    if let page = recipe.page.flatMap({ address(of: $0, homes) }) {
      all.append(Paragraph(kind: .credit, text: page))
    }
    return all
  }

  private static func words(of part: StepPart, in recipe: Recipe, _ book: RecipeBook) -> String {
    switch part {
    case .text(let words), .note(let words), .cookware(let words): words
    case .ingredient(let name, let amount, let note, _):
      // Behind the name and apart from it: "the rice noodles (200 g, the thin ones)".
      book.name(name, in: recipe) + aside([amount, note])
    case .timer(let name, let amount):
      [name, amount].compactMap(\.self).filter { !$0.isEmpty }.joined(separator: " ")
    }
  }

  private static func aside(_ words: [String?]) -> String {
    let said = words.compactMap(\.self).filter { !$0.isEmpty }
    return said.isEmpty ? "" : " (\(said.joined(separator: ", ")))"
  }

  /// Some files name a folder or a device as their source, which is nobody's credit.
  private static func isPlace(_ source: String, _ homes: Set<String>) -> Bool {
    source.split(separator: " ").contains { word in
      word.contains("://") || word.hasPrefix("/") || word.hasPrefix("~/") || word.hasPrefix("../")
        || word.count(where: { $0 == "/" }) > 1 || word.contains(#":\"#)
        || isHome(word.trimmingCharacters(in: .punctuationCharacters), homes)
    }
  }

  /// Nil for a page on the home network or the household's own server. A name and password
  /// in it never go along.
  private static func address(of page: URL, _ homes: Set<String>) -> String? {
    guard let host = page.host(), host.contains("."), !isHome(host, homes),
      var parts = URLComponents(url: page, resolvingAgainstBaseURL: false)
    else { return nil }
    (parts.user, parts.password) = (nil, nil)
    return parts.string
  }

  private static func isHome(_ host: String, _ homes: Set<String>) -> Bool {
    homes.contains(host.lowercased()) || host.contains(".") && Connection.isHome(host)
  }
}

extension Recipe {
  /// Kept under `private/`, so a person is told before it goes anywhere.
  public var isPrivate: Bool { path.hasPrefix("private/") }

  /// "Serves 2", "Makes 500 ml", "18 minutes".
  public var facts: [String] {
    let served = serves.map { $0.first?.isNumber == true ? "Serves \($0)" : $0 }
    return [served, makesWords.map { "Makes \($0)" }, time].compactMap(\.self)
  }

  public struct Group: Identifiable, Equatable, Sendable {
    public let id: Int
    public let name: String?
    public var lines: [RecipeLine]

    public var title: String { name.map { "\($0) ingredients" } ?? "Ingredients" }
  }

  /// Lines by section, in the recipe's own order.
  public var groups: [Group] {
    lines.reduce(into: []) { groups, line in
      if groups.last?.name == line.section, !groups.isEmpty {
        groups[groups.count - 1].lines.append(line)
      } else {
        groups.append(Group(id: line.seq, name: line.section, lines: [line]))
      }
    }
  }
}

extension RecipeSection {
  public var title: String { name ?? "Steps" }
}

extension RecipeBook {
  /// The recipe and every one used inside it, each once, as they are first met.
  func family(of recipe: Recipe) -> [Recipe] {
    var all = [recipe]
    var place = 0
    while place < all.count {
      for other in all[place].lines.compactMap({ $0.refRecipeId.flatMap { self[$0] } })
      where !all.contains(where: { $0.id == other.id }) {
        all.append(other)
      }
      place += 1
    }
    return all
  }

  /// Uses a recipe that isn't on the phone: missing, unreadable or never written.
  func isOutOfReach(_ line: RecipeLine) -> Bool {
    line.isRecipe && line.refRecipeId.flatMap { self[$0] } == nil
  }

  /// What a line calls for. A recipe used here goes by its title, not its file's name.
  public func name(of line: RecipeLine) -> String {
    if let other = line.refRecipeId.flatMap({ self[$0] }) { return other.title }
    return !line.isRecipe ? line.rawName : line.rawName.replacing("-", with: " ")
  }

  /// The same for a name met in a step. One the recipe gives in its own words stays.
  public func name(_ name: String, in recipe: Recipe) -> String {
    recipe.lines.first { $0.isRecipe && $0.rawName == name }.map { self.name(of: $0) } ?? name
  }

  /// Everything it takes, with what the recipes inside it take, but for what is probably at
  /// home and what nobody buys. A recipe that can't be followed is named itself.
  func toBuy(for recipe: Recipe) -> [String] {
    let staples = Set(ingredients.filter { $0.staple != nil }.map(\.id))
    return family(of: recipe).flatMap(\.lines).filter { line in
      !line.negligible && (!line.isRecipe || isOutOfReach(line))
        && line.ingredientId.map { !staples.contains($0) } ?? true
    }.map(name).uniqued()
  }
}

extension Array where Element == String {
  /// Each once, where it first stood, whatever its capitals.
  func uniqued() -> [String] {
    var seen: Set<String> = []
    return filter { seen.insert($0.lowercased()).inserted }
  }
}
