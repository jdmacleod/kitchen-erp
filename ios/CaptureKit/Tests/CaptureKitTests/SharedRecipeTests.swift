import Foundation
import PDFKit
import Testing

@testable import CaptureKit

@Suite struct SharedRecipeTests {
  private let server = try! Connection(code: code("https://kitchen.gullwing.example"))

  private func book(_ recipes: String..., ingredients: String = "") throws -> RecipeBook {
    let root = FileManager.default.temporaryDirectory.appending(path: UUID().uuidString)
    defer { try? FileManager.default.removeItem(at: root) }
    let copy = KitchenCopy(root: root)
    try copy.keep(
      recipes: Data(#"{"items":[\#(recipes.joined(separator: ","))]}"#.utf8),
      ingredients: Data(#"{"items":[\#(ingredients)]}"#.utf8), at: .now)
    return try #require(try copy.read())
  }

  private func shared(_ book: RecipeBook, _ id: UUID = Written.noodles) throws -> SharedRecipe {
    SharedRecipe(try #require(book[id]), in: book, server: server)
  }

  private func read(_ page: Data?) throws -> String {
    let page = try #require(page)
    let text = try #require(PDFDocument(data: page)?.string)
    return Self.flat(text)
  }

  private static func flat(_ text: String) -> String {
    text.split(whereSeparator: \.isWhitespace).joined(separator: " ")
  }

  /// 6E.13
  @Test func itReadsWholeInAMessage() throws {
    let text = try shared(book(Written.noodlesJSON, Written.syrupJSON)).text()
    #expect(
      text == """
        Glowworm Noodles
        Serves 2 · 18 min

        Ingredients
        • 200 g rice noodles (the thin ones)

        Sauce ingredients
        • 1–1.5 cups green onion
        • 1/3 cup Crème de prune
        • a pinch chili

        Steps
        1. Boil rice noodles (200 g, the thin ones) for 8 minutes.

        Note: Keep a cup of the water.

        2. Drain in a colander

        Sauce
        1. the syrup (1/3 cup) and glitter

        From Wren Abernathy
        https://recipes.example/glowworm

        Crème de prune
        a jar · Makes 500 ml

        Note: The steps aren't included.
        """)
  }

  @Test func whatToBuyIsAskedForAndLeavesStaplesOut() throws {
    let plain = try shared(book(Written.noodlesJSON, Written.syrupJSON))
    #expect(plain.toBuy == ["rice noodles", "green onion", "chili"])
    #expect(!plain.text().contains("We need"))
    #expect(
      plain.text(askingFor: true)
        .hasPrefix("Dinner tonight? We need rice noodles, green onion, and chili.\n\nGlowworm"))
    let staple = Written.onionJSON.replacing(#""staple":null"#, with: #""staple":"assumed""#)
    let less = try shared(book(Written.noodlesJSON, Written.syrupJSON, ingredients: staple))
    #expect(less.toBuy == ["rice noodles", "chili"])
  }

  @Test func aRecipeThatIsNotHereIsNamed() throws {
    let alone = try shared(book(Written.noodlesJSON))
    #expect(alone.left == ["plum syrup"] && alone.toBuy.contains("plum syrup"))
    #expect(alone.text().contains("• 1/3 cup plum syrup (its recipe isn't here)"))
  }

  @Test func twoThatUseEachOtherEachComeOnce() throws {
    let back = Written.noodlesJSON
      .replacing(Written.noodles.uuidString, with: "SELF")
      .replacing(Written.syrup.uuidString, with: Written.noodles.uuidString)
      .replacing("SELF", with: Written.syrup.uuidString)
      .replacing("Glowworm Noodles", with: "Mirror Noodles")
    let text = try shared(book(Written.noodlesJSON, back)).text()
    #expect(text.components(separatedBy: "\nServes 2").count == 3)
  }

  /// 6E.14: every private thing the copy or a later server could hold.
  @Test func nothingAboutTheHouseholdGoesAlong() throws {
    let login = "ann:s3cret" + "@"
    let secrets = [
      "private/", "harbour-drawer", "glowworm.cook", "basics/", "plum-syrup", "famtag", "9.87",
      "Juniper Market", "Attic kitchen", "gone off twice", "gullwing", "192.168", "volume", "s3cret",
      Written.noodles.uuidString, Written.onion.uuidString, "scallion",
    ]
    let full = Written.noodlesJSON
      .replacing("mains/noodles/glowworm.cook", with: "private/harbour-drawer/glowworm.cook")
      .replacing(#"["dinner"]"#, with: #"["famtag"],"price":"9.87","store":"Juniper Market""#)
      .replacing(
        #""title":"#,
        with: #""kitchen":"Attic kitchen","kept_note":"gone off twice","title":"#
      )
      .replacing("./basics/plum-syrup", with: "../../private/basics/plum-syrup")
    let sources = [
      ("Wren Abernathy", "https://\(login)recipes.example/glowworm"),
      ("/volume/drawer/old.cook", "https://kitchen.gullwing.example/cook/1"),
      ("kitchen.gullwing.example", "http://192.168.1.20:8080/cook/recipes/1"),
      ("http://192.168.1.20/x", "http://192.168.1.20/x"),
    ]
    for (who, page) in sources {
      let recipe = full.replacing("Wren Abernathy", with: who)
        .replacing("https://recipes.example/glowworm", with: page)
      let shared = try shared(book(recipe, Written.syrupJSON, ingredients: Written.onionJSON))
      #expect(shared.privateTitles == ["Glowworm Noodles"])
      let pdf = try #require(RecipePage.pdf(of: shared, askingFor: true))
      let document = try #require(PDFDocument(data: pdf))
      let facts = String(describing: document.documentAttributes ?? [:])
      for text in [shared.text(askingFor: true), try read(pdf), facts] {
        for secret in secrets {
          #expect(!text.localizedCaseInsensitiveContains(secret), "\(secret) in \(who)")
        }
      }
    }
    let credited = try shared(book(full.replacing("https://", with: "https://\(login)")))
    #expect(credited.text().contains("\nhttps://recipes.example/glowworm"))
  }

  /// 6E.13 as a page, on both papers, for a recipe of several pages.
  @Test(arguments: [RecipePage.Paper.letter, .a4])
  func aLongRecipeIsWholeAsAPage(paper: RecipePage.Paper) throws {
    let steps = (1...150).map { #"[{"t":"text","v":"Stir the pot for turn \#($0)z and wait."}]"# }
    let long = Written.plain("Long stew", id: Written.noodles, path: "long.cook").replacing(
      #""body":null"#, with: #""body":[{"name":null,"steps":[\#(steps.joined(separator: ","))]}]"#)
    let pdf = try #require(RecipePage.pdf(of: try shared(book(long)), on: paper))
    let document = try #require(PDFDocument(data: pdf))
    #expect(document.pageCount > 2)
    #expect(
      document.documentAttributes?[PDFDocumentAttribute.titleAttribute] as? String == "Long stew")
    let text = try read(pdf)
    for turn in 1...150 {
      #expect(text.contains("\(turn). Stir the pot for turn \(turn)z and wait."))
    }
  }

  @Test func aPageSaysWhatAMessageDoes() throws {
    let shared = try shared(book(Written.noodlesJSON, Written.syrupJSON))
    #expect(try read(RecipePage.pdf(of: shared)) == Self.flat(shared.text()))
  }

  @Test(arguments: [
    ("Glowworm Noodles", "Glowworm Noodles.pdf"), ("../../a/b: c", "a b c.pdf"),
    ("!?", "Recipe.pdf"),
  ])
  func aPageIsNamedAfterItsRecipe(title: String, name: String) {
    #expect(RecipePage.fileName(for: title) == name)
  }
}
