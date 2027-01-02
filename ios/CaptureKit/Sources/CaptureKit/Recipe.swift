import Foundation

/// A recipe as `GET /phone/recipes` gives it (docs/spec/21, 6E). The server has read the
/// file already, so the phone has no reading of its own to disagree with.
public struct Recipe: Decodable, Equatable, Identifiable, Sendable {
  public let id: UUID
  public let title: String
  /// Where it is in the collection: "mains/pasta/noodles.cook".
  public let path: String
  public let tags: [String]
  public let servings: String?
  public let servingsText: String?
  public let makes: String?
  public let time: String?
  public let source: String?
  public let sourceUrl: String?
  public let lines: [RecipeLine]
  /// Nil for one the server read before it kept steps.
  public let body: [RecipeSection]?

  /// "mains/pasta", or nil at the top.
  public var folder: String? {
    path.lastIndex(of: "/").map { String(path[..<$0]) }
  }

  public var serves: String? { servingsText ?? servings.map(Amount.words) }

  /// "500%ml" as written in the file reads as "500 ml".
  public var makesWords: String? { makes?.replacing("%", with: " ") }

  /// Only an address on the web is ever opened.
  public var page: URL? {
    guard let sourceUrl, let url = URL(string: sourceUrl), url.host() != nil,
      ["http", "https"].contains(url.scheme?.lowercased())
    else { return nil }
    return url
  }
}

/// One ingredient line as written, and what the server matched it to.
public struct RecipeLine: Decodable, Equatable, Identifiable, Sendable {
  public let seq: Int
  public let section: String?
  public let rawName: String
  let qtyKind: String
  let qty: String?
  let qtyHigh: String?
  let qtyText: String?
  let unitText: String?
  public let note: String?
  public let negligible: Bool
  public let resolution: String
  public let ingredientId: UUID?
  /// Another recipe used here, as the file names it, and the recipe itself if there is one.
  public let refPath: String?
  public let refRecipeId: UUID?

  public var id: Int { seq }

  /// Whether it uses another recipe, here or not.
  var isRecipe: Bool { refPath != nil || refRecipeId != nil }

  /// "2 cups", "1–2 tsp", "a handful", or nothing.
  public var amount: String {
    let number =
      switch qtyKind {
      case "number": qty.map(Amount.words)
      case "range": qty.map { "\(Amount.words($0))–\(qtyHigh.map(Amount.words) ?? "")" }
      case "text": qtyText
      default: nil as String?
      }
    return [number, unitText].compactMap(\.self).filter { !$0.isEmpty }.joined(separator: " ")
  }
}

public struct RecipeSection: Decodable, Equatable, Sendable {
  public let name: String?
  public let steps: [[StepPart]]

  /// The steps as they are read: numbered, but for a note, which stands between them.
  public var numbered: [Step] {
    var count = 0
    return steps.enumerated().map { place, parts in
      if case .note = parts.first, parts.count == 1 { return Step(id: place, number: nil, parts) }
      count += 1
      return Step(id: place, number: count, parts)
    }
  }
}

public struct Step: Equatable, Identifiable, Sendable {
  public let id: Int
  public let number: Int?
  public let parts: [StepPart]

  init(id: Int, number: Int?, _ parts: [StepPart]) {
    (self.id, self.number, self.parts) = (id, number, parts)
  }
}

/// A piece of a step.
public enum StepPart: Equatable, Sendable {
  case text(String)
  case note(String)
  /// `recipe` is the recipe it names, when it is one.
  case ingredient(name: String, amount: String, note: String?, recipe: UUID?)
  case cookware(String)
  case timer(name: String?, amount: String)
}

extension StepPart: Decodable {
  private enum CodingKeys: String, CodingKey {
    case t, v, name, alias, qty, unit, note, recipeId
  }

  public init(from decoder: any Decoder) throws {
    let values = try decoder.container(keyedBy: CodingKeys.self)
    func text(_ key: CodingKeys) throws -> String? {
      try values.decodeIfPresent(String.self, forKey: key)
    }
    let amount = try [text(.qty).map(Amount.words), text(.unit)].compactMap(\.self)
      .filter { !$0.isEmpty }.joined(separator: " ")
    switch try values.decode(String.self, forKey: .t) {
    case "note": self = .note(try text(.v) ?? "")
    case "ingredient", "reference":
      self = .ingredient(
        name: try text(.alias) ?? text(.name) ?? "", amount: amount, note: try text(.note),
        recipe: try values.decodeIfPresent(UUID.self, forKey: .recipeId))
    case "cookware":
      self = .cookware(
        [try text(.name) ?? "", amount].filter { !$0.isEmpty }.joined(separator: " "))
    case "timer": self = .timer(name: try text(.name), amount: amount)
    // A kind this app doesn't know, from a newer server: its words if it has any.
    default: self = .text(try text(.v) ?? text(.name) ?? "")
    }
  }
}

/// An ingredient the household's recipes are matched to.
public struct Ingredient: Decodable, Equatable, Identifiable, Sendable {
  public let id: UUID
  public let name: String
  public let spellings: [String]
  public let categoryKey: String?
  public let parentId: UUID?
  /// "assumed" when it is probably at home.
  public let staple: String?
}
