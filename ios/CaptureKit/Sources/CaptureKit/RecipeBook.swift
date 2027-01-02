import Foundation

/// The household's recipes, to browse and search with no signal.
public struct RecipeBook: Equatable, Sendable {
  /// By title.
  public let recipes: [Recipe]
  public let ingredients: [Ingredient]
  private let places: [UUID: Int]
  /// What each recipe can be found by, in the order of `recipes`.
  private let index: [Entry]

  private struct Entry: Equatable {
    let title: [String]
    let all: [String]
  }

  public init(recipes: [Recipe] = [], ingredients: [Ingredient] = []) {
    let sorted = recipes.sorted {
      let order = $0.title.localizedStandardCompare($1.title)
      return order == .orderedSame ? $0.path < $1.path : order == .orderedAscending
    }
    let known = Dictionary(ingredients.map { ($0.id, $0) }) { first, _ in first }
    self.recipes = sorted
    self.ingredients = ingredients
    places = Dictionary(uniqueKeysWithValues: sorted.enumerated().map { ($1.id, $0) })
    index = sorted.map { recipe in
      let title = Self.terms(recipe.title)
      let names = recipe.lines.flatMap { line in
        let match = line.ingredientId.flatMap { known[$0] }
        return [line.rawName] + (match.map { [$0.name] + $0.spellings } ?? [])
      }
      return Entry(title: title, all: title + (recipe.tags + names).flatMap(Self.terms))
    }
  }

  public subscript(id: UUID) -> Recipe? { places[id].map { recipes[$0] } }

  /// Those that have every word, by title, ingredient (any of its spellings) or tag. Ones
  /// whose title has them all come first.
  public func search(_ text: String, in folder: String? = nil, tagged tag: String? = nil)
    -> [Recipe]
  {
    let wanted = Self.terms(text)
    func has(_ terms: [String]) -> Bool {
      wanted.allSatisfy { want in terms.contains { $0.hasPrefix(want) } }
    }
    let found = zip(recipes, index).filter { recipe, entry in
      (folder.map { Self.isIn($0, recipe) } ?? true) && (tag.map(recipe.tags.contains) ?? true)
        && has(entry.all)
    }
    guard !wanted.isEmpty else { return found.map(\.0) }
    return found.filter { has($0.1.title) }.map(\.0) + found.filter { !has($0.1.title) }.map(\.0)
  }

  /// Every folder a recipe is in, with those around it: "mains", "mains/pasta".
  public var folders: [String] {
    var all: Set<String> = []
    for recipe in recipes {
      var folder = recipe.folder
      while let name = folder, all.insert(name).inserted {
        folder = name.lastIndex(of: "/").map { String(name[..<$0]) }
      }
    }
    // Folder by folder, so that "mains-old" doesn't come between "mains" and what is in it.
    return all.sorted { one, other in
      let (one, other) = (one.split(separator: "/"), other.split(separator: "/"))
      for (left, right) in zip(one, other) where left != right {
        return left.localizedStandardCompare(right) == .orderedAscending
      }
      return one.count < other.count
    }
  }

  public var tags: [String] {
    Set(recipes.flatMap(\.tags)).sorted { $0.localizedStandardCompare($1) == .orderedAscending }
  }

  private static func isIn(_ folder: String, _ recipe: Recipe) -> Bool {
    recipe.path.hasPrefix("\(folder)/")
  }

  /// Words without case or accents, so that "creme" finds "Crème".
  private static func terms(_ text: String) -> [String] {
    text.folding(
      options: [.caseInsensitive, .diacriticInsensitive, .widthInsensitive], locale: nil
    )
    .split { !$0.isLetter && !$0.isNumber }.map(String.init)
  }
}
