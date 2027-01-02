import Foundation

@testable import CaptureKit

/// Invented recipes, in the server's own words.
enum Written {
  static let noodles = UUID(uuidString: "bbbbbbbb-bbbb-4bbb-abbb-bbbbbbbbbbba")!
  static let syrup = UUID(uuidString: "cccccccc-cccc-4ccc-accc-ccccccccccca")!
  static let onion = UUID(uuidString: "eeeeeeee-eeee-4eee-aeee-eeeeeeeeeeea")!

  static let noodlesJSON = #"""
    {"id":"\#(noodles)","title":"Glowworm Noodles","path":"mains/noodles/glowworm.cook",
     "tags":["dinner"],"servings":"2","servings_text":null,"makes":null,"time":"18 min",
     "source":"Wren Abernathy","source_url":"https://recipes.example/glowworm",
     "lines":[
      {"seq":1,"section":null,"raw_name":"rice noodles","qty_kind":"number","qty":"200",
       "qty_high":null,"qty_text":null,"unit_text":"g","note":"the thin ones",
       "negligible":false,"resolution":"unmatched","ingredient_id":null,"ref_path":null,
       "ref_recipe_id":null},
      {"seq":2,"section":"Sauce","raw_name":"green onion","qty_kind":"range","qty":"1",
       "qty_high":"1.5000","qty_text":null,"unit_text":"cups","note":null,
       "negligible":false,"resolution":"alias","ingredient_id":"\#(onion)","ref_path":null,
       "ref_recipe_id":null},
      {"seq":3,"section":"Sauce","raw_name":"plum syrup","qty_kind":"number",
       "qty":"0.3333333333333333333333333333","qty_high":null,"qty_text":null,
       "unit_text":"cup","note":null,"negligible":false,"resolution":"recipe",
       "ingredient_id":null,"ref_path":"./basics/plum-syrup","ref_recipe_id":"\#(syrup)"},
      {"seq":4,"section":"Sauce","raw_name":"chili","qty_kind":"text","qty":null,
       "qty_high":null,"qty_text":"a pinch","unit_text":null,"note":null,
       "negligible":false,"resolution":"unmatched","ingredient_id":null,"ref_path":null,
       "ref_recipe_id":null}],
     "body":[
      {"name":null,"steps":[
       [{"t":"text","v":"Boil "},{"t":"ingredient","name":"rice noodles","qty":"200",
         "unit":"g","note":"the thin ones","seq":1,"ref_path":null,"recipe_id":null,
         "alias":null,"hints":[]},{"t":"text","v":" for "},
        {"t":"timer","name":null,"qty":"8","unit":"minutes"},{"t":"text","v":"."}],
       [{"t":"note","v":"Keep a cup of the water."}],
       [{"t":"text","v":"Drain in a "},{"t":"cookware","name":"colander","qty":null}]]},
      {"name":"Sauce","steps":[
       [{"t":"ingredient","name":"plum syrup","qty":"0.3333333333333333333333333333",
         "unit":"cup","note":null,"seq":3,"ref_path":"./basics/plum-syrup",
         "recipe_id":"\#(syrup)","alias":"the syrup","hints":[]},
        {"t":"sparkle","v":" and glitter"}]]}]}
    """#

  static func plain(_ title: String, id: UUID = UUID(), path: String, tags: String = "")
    -> String
  {
    #"""
    {"id":"\#(id)","title":"\#(title)","path":"\#(path)","tags":[\#(tags)],"servings":null,
     "servings_text":"a jar","makes":"500%ml","time":null,"source":null,
     "source_url":"javascript:alert(1)","lines":[],"body":null}
    """#
  }

  static let syrupJSON = plain("Crème de prune", id: syrup, path: "basics/plum-syrup.cook")

  static let onionJSON = #"""
    {"id":"\#(onion)","name":"scallion","spellings":["green onion","spring onion"],
     "category_key":"produce","parent_id":null,"staple":null}
    """#
}
