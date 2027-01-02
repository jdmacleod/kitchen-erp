#if DEBUG
  import CaptureKit
  import Foundation

  /// Invented recipes, in the server's own words, for `--sample-receipts`.
  enum SampleRecipes {
    static func keep(in copy: KitchenCopy, at moment: Date) throws {
      let items = [noodles, syrup] + plain
      try copy.keep(
        recipes: Data(#"{"items":[\#(items.joined(separator: ","))]}"#.utf8),
        ingredients: Data(#"{"items":[]}"#.utf8), at: moment)
    }

    private static let syrupID = "cccccccc-cccc-4ccc-accc-ccccccccccca"

    private static func line(
      _ seq: Int, _ name: String, _ qty: String?, _ unit: String?, section: String? = nil,
      note: String? = nil, recipe: String? = nil
    ) -> String {
      #"""
      {"seq":\#(seq),"section":\#(json(section)),"raw_name":"\#(name)",
       "qty_kind":"\#(qty == nil ? "none" : "number")","qty":\#(json(qty)),"qty_high":null,
       "qty_text":null,"unit_text":\#(json(unit)),"note":\#(json(note)),"negligible":false,
       "resolution":"unmatched","ingredient_id":null,
       "ref_path":\#(recipe == nil ? "null" : #""../basics/plum-syrup""#),
       "ref_recipe_id":\#(json(recipe))}
      """#
    }

    private static func json(_ text: String?) -> String { text.map { "\"\($0)\"" } ?? "null" }

    private static let noodles = #"""
      {"id":"bbbbbbbb-bbbb-4bbb-abbb-bbbbbbbbbbba","title":"Glowworm Noodles",
       "path":"mains/noodles/glowworm.cook","tags":["dinner","quick"],"servings":"2",
       "servings_text":null,"makes":null,"time":"18 minutes","source":"Wren Abernathy",
       "source_url":"https://recipes.example/glowworm","lines":[
        \#(line(1, "rice noodles", "200", "g", note: "the thin ones")),
        \#(line(2, "shrimp", "0.5", "lb", note: "peeled")),
        \#(line(3, "green onion", "3", nil)),
        \#(line(4, "plum syrup", "0.3333333333333333333333333333", "cup", section: "Sauce", recipe: syrupID)),
        \#(line(5, "soy sauce", "2", "tbsp", section: "Sauce")),
        \#(line(6, "sesame seeds", nil, nil, section: "Sauce"))],
       "body":[
        {"name":null,"steps":[
         [{"t":"text","v":"Boil the "},{"t":"ingredient","name":"rice noodles","qty":"200",
           "unit":"g","note":null},{"t":"text","v":" for "},
          {"t":"timer","name":null,"qty":"8","unit":"minutes"},{"t":"text","v":", then drain."}],
         [{"t":"note","v":"Keep a cup of the cooking water for the sauce."}],
         [{"t":"text","v":"Fry the "},{"t":"ingredient","name":"shrimp","qty":"0.5",
           "unit":"lb","note":null},{"t":"text","v":" in a "},
          {"t":"cookware","name":"wide pan","qty":null},
          {"t":"text","v":" until pink on both sides, and set them aside while you make the sauce."}]]},
        {"name":"Sauce","steps":[
         [{"t":"text","v":"Warm the "},{"t":"ingredient","name":"plum syrup",
           "qty":"0.3333333333333333333333333333","unit":"cup","note":null,
           "recipe_id":"\#(syrupID)"},{"t":"text","v":" with the "},
          {"t":"ingredient","name":"soy sauce","qty":"2","unit":"tbsp","note":null},
          {"t":"text","v":", then toss everything together."}]]}]}
      """#

    private static let syrup = #"""
      {"id":"\#(syrupID)","title":"Plum syrup","path":"basics/plum-syrup.cook",
       "tags":["basics"],"servings":null,"servings_text":null,"makes":"500%ml",
       "time":"40 minutes","source":null,"source_url":null,
       "lines":[\#(line(1, "plums", "1", "kg")),\#(line(2, "sugar", "300", "g"))],
       "body":[{"name":null,"steps":[[{"t":"text","v":"Simmer "},
        {"t":"ingredient","name":"plums","qty":"1","unit":"kg","note":null},
        {"t":"text","v":" and "},
        {"t":"ingredient","name":"sugar","qty":"300","unit":"g","note":null},
        {"t":"text","v":" for "},{"t":"timer","name":null,"qty":"40","unit":"minutes"},
        {"t":"text","v":", then strain."}]]}]}
      """#

    private static let plain = [
      ("Bramble crumble", "desserts"), ("Crème of leek soup", "soups"),
      ("Lantern stew", "private/family"),
      ("Thistle salad with a very long name for a small bowl", "sides"),
    ].map { title, folder in
      #"""
      {"id":"\#(UUID().uuidString)","title":"\#(title)","path":"\#(folder)/sample.cook",
       "tags":["sample"],"servings":"4","servings_text":null,"makes":null,"time":null,
       "source":null,"source_url":null,"lines":[\#(line(1, "leeks", "2", nil))],"body":null}
      """#
    }
  }
#endif
