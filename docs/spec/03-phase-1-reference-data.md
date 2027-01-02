# 03 — Phase 1: Reference Data

Phase 1 builds everything that purchases will later point at: a running skeleton, the unit system and conversion library, the ingredient and product catalog, and vendors on a map. It ships no workflow that saves money or time by itself, so its success measure is different: at the end of Phase 1, adding a new product or a new farm stand should take well under a minute, and the conversion library should be trustworthy enough that nobody needs to think about it again.

The phase was divided into five sub-phases, and two more were added after it shipped: 1F (vendor interchange) and 1G (ingredient vocabulary). 1A must come first. 1B is independent of 1C–1E and can be built in parallel. 1E depends on 1D. 1F depends on 1D, and 1G on 1C.

## 1A — Foundation

Stand up the repository layout described in `CLAUDE.md`, the Compose services described in the architecture document, and the two database roles with append-only enforcement scaffolding ready for Phase 2. Implement users, cookie sessions backed by the `session` table, API tokens, the `idempotency_key` table and the header handling described in the architecture document, and a first-run flow that creates the initial admin from the command line (`kerp create-admin`). Build the application shell in the frontend: login, navigation, and an empty state for each catalog area. Provide `.env.example` with every variable documented, declare the optional recipes bind mount, adopt the logging policy from the architecture document, and make a clean checkout followed by `docker compose up` produce a working, empty system.

### Acceptance criteria

1. From a clean checkout, `cp .env.example .env && docker compose up -d` followed by `kerp migrate` and `kerp create-admin` yields a system where the admin can log in through the browser.
2. The first migration enables `postgis` and `pg_trgm`, creates `kerp_app` privileges as specified, and is fully reversible.
3. `GET /api/v1/health` reports database connectivity, migration head, model-server reachability, and ingest queue depth, and returns a healthy overall status when the model server is unreachable, noting it as degraded rather than failed.
4. An admin can create a member user and can create and revoke API tokens; a revoked token is rejected on its next use; token plaintext is shown exactly once.
5. Decimals in any API response are JSON strings, verified by a test that inspects a serialized response.
6. The test suite runs with one command inside the `api` container against a real PostgreSQL instance and passes.
7. A retried `POST` carrying the same `Idempotency-Key` and the same body replays the stored response; the same key with a different body is rejected with a 422.
8. Revoking a session makes its cookie invalid on the next request, and "log out everywhere" revokes all of a user's sessions.
9. (#75) An admin can edit a member's name, email and role, deactivate and reactivate them, and set a new password for them. Deactivating revokes the member's sessions and API tokens at once, and setting a password revokes their sessions. An admin cannot demote or deactivate themselves, so the last active admin can never be removed through the API. Any user can change their own password with the current one; that keeps the current session and revokes the others.

## 1B — Units and the conversion library

Seed the `unit` table and implement `app/units/` as a pure library with no database or network access. Callers pass in the data the library needs; the service layer is responsible for loading it.

The seeded units and their exact factors to base are as follows. Mass, to grams: `mg` 0.001, `g` 1, `kg` 1000, `oz` 28.349523125, `lb` 453.59237. Volume, to millilitres, using US customary definitions: `ml` 1, `l` 1000, `tsp` 4.92892159375, `tbsp` 14.78676478125, `fl_oz` 29.5735295625, `cup` 236.5882365, `pt` 473.176473, `qt` 946.352946, `gal` 3785.411784. Count, to each: `each` 1, `dozen` 12. Bunch, a dimension of its own (#371): `bunch` 1, with the aliases "bunches" and "bnch". Each unit carries aliases covering common spellings, plurals, and abbreviations, and a parser resolves free text such as "lbs", "Tbsp", or "fluid ounces" to a unit code or reports that it cannot. The distinction between `T` and `t` as tablespoon and teaspoon is honoured; every other alias is case-insensitive. Metric cups are out of scope for now; US customary is assumed throughout.

The core function is `convert(qty, from_unit, context) -> CanonicalQty | ConversionFailure`. The context carries the ingredient's canonical unit, its density if any, its named measures, and optionally a product's pack and density override. Resolution proceeds in a fixed order. If `from_unit` is `each` and a product with a pack is supplied, that is one pack, ahead of any measure, even one labelled "each": an "each" measure weighs a piece, and a pack may hold many (issue 357). Otherwise, if the product names its pieces beside a weight or volume ("10.5 oz, 1 loaf") and `from_unit` is that name, one piece is the pack over its pieces: "0.5 loaf" is half of 10.5 oz (provenance `pack`). This comes before the ingredient's measures, because a loaf weighs what its own label says, and a bread sold by the loaf is costed through the product that priced it even when it isn't pinned. A pack counted in pieces ("8 each, 8 rolls") names pieces but weighs none, so its name falls through to the measures. Otherwise, if `from_unit` is a named measure label for the ingredient, multiply by that measure's canonical quantity. A measure label and a piece name match their plurals too: "2 loaves" is two of "loaf". A label may carry a qualifier after a comma, as USDA's portions do ("tbsp, whole"): when no measure is named exactly like `from_unit`, the one measure whose label before the comma is `from_unit` stands for it, and two such measures ("cup, chopped", "cup, sliced") mean neither is used and the `no_density` failure names them. `from_unit` "each" with no "each" measure, for an ingredient whose canonical unit is a mass or a volume, is that many of its measure for one piece (the first of "whole" and "medium" it has); a counted ingredient keeps counting pieces (amended 2026-11-04). `CONVERT_VERSION` is 6. For one pack, convert the pack quantity recursively and multiply. When the canonical unit is a count and the pack states its pieces beside a weight or volume, one pack is that many pieces (bridge `pack_count`). When the pack is itself counted in pieces (8 each, 1 dozen) and the canonical unit is a mass or a volume, one piece is the ingredient's measure for one, the first of "each", "whole" and "medium" it has; the provenance is `pack` via that measure. Without such a measure the pack has no weight and the conversion fails with `no_pack`. A pack's pieces never turn a weight into a count: a product's piece weight answers a quantity in its named pieces only, and a count canonical unit still needs the ingredient's measure. If `from_unit` shares a dimension with the canonical unit, apply the unit factors. If it crosses between mass and volume, use the product's density override if present, otherwise the ingredient's density, otherwise fail with `no_density`. If it is a count unit with no applicable measure or pack, fail with `unknown_measure`, or with `no_pack` when a product was supplied but has no pack. A bunch is never a piece (#371): a quantity in bunches, or a pack counted in bunches (one pack of "1 bunch" for "1 each" of the product), reaches the canonical unit only through the ingredient's measure labelled "bunch" (provenance `measure`, or `pack` via it). Without that measure it fails with `no_bunch_weight`, and the failure carries how many bunches it was. No piece measure ("each", "whole", "medium") ever weighs a bunch, and a bunch pack takes no pieces. A null quantity fails with `no_qty`. There are no other outcomes, and in particular there is no default density. Two named anti-patterns from the reference projects illustrate what is forbidden: Mealie silently rewrites "ounce" to "fluid ounce" whenever the other operand is a volume, and cookcli's pantry treats any quantity under 100 g or 100 ml as "low" when no threshold was given. Neither guess may appear here in any form.

Every result carries provenance: which bridge was used, its source, and whether it was confirmed. This lets later phases say not only what a recipe costs but how much of that figure rests on unconfirmed estimates.

### Acceptance criteria

9. `kerp seed units` is idempotent and produces exactly the units and factors listed above, stored in an unconstrained `numeric` column so that eleven-decimal factors survive intact.
10. Property-based tests show that converting any quantity from unit A to unit B and back within one dimension returns the original to within one part in 10⁹, and that converting A→B→C equals A→C.
11. The unit parser resolves at least the aliases enumerated in its test table, distinguishes `T` from `t`, and returns a typed failure for unknown text rather than raising.
12. Table-driven tests cover every branch of the resolution order, including the precedence of a product density override over an ingredient density, and each of the failure types. Property-based tests show that a bunch is weighed exactly through the "bunch" measure and never through a piece measure (#371).
13. `convert` performs no I/O, verified by the library having no imports from the database, HTTP, or filesystem layers.
14. Every successful result includes bridge provenance, and a result that used no bridge says so explicitly.

## 1C — Ingredients, measures, and products

Provide create, read, update, and deactivate for ingredients, their named measures, and products, through both API and UI. Deactivation rather than deletion is the rule for anything a purchase could reference.

Creating an ingredient asks for a name, a category, and a canonical unit, with the canonical unit defaulting to grams. An ingredient created together with a product whose pack is a volume defaults to millilitres instead, unless the request names a unit or a standard entry supplies one (issue 358). Changing an ingredient's canonical unit recomputes its prices. Its named measures are stored in the old unit and can't be converted without a density, so a change of unit while it has measures returns `409 measures_in_old_unit`, listing them, unless the request sets `drop_measures`. The measures are then deleted in the same transaction. Density, yield, and perishability are optional and may be filled in later. When the optional USDA reference table has been loaded, the ingredient form offers suggestions: searching the reference descriptions by trigram similarity and proposing a density derived from a cup or tablespoon portion weight, or named measures derived from portions like "1 clove" or "1 medium". Accepting a suggestion records `source = usda` and leaves it unconfirmed until a human confirms or replaces it. A `kerp import usda-portions --path <dir>` command loads the reference table from a local FoodData Central CSV download; the system works fully without it.

Creating a product asks for the ingredient it fulfils, with inline creation of a new ingredient from the same form, and then brand, name, pack, barcode, quality rating, and exclusive vendor, all optional except name. The product list is searchable by name, brand, ingredient, and barcode using trigram matching, and this search is exposed as a typeahead endpoint that Phase 2's review and manual-entry screens will reuse. It must return useful results within a keystroke or two for a catalog of a few thousand products.

**Product names are short (#347).** A product's name carries no brand in front and no pack size, in sentence case, because brand and pack have fields of their own: brand "Harbor Light", name "Thick cut bacon", pack 12 oz. `product_names.short_name` makes one from a title. It drops a leading brand (the product's own, its first two or more words, or any spelling the brand dataset, its aliases or the household's products know) and a trailing ", Brand". It drops trailing pack text (", 12 oz", " - 5 Oz", " 12oz Bag", ", 6 cans / 12 fl oz", "NET WT …", "Each"), but only when the product's pack is known. It drops retail banners in capitals ("BIG DEAL!"). A name in capitals or Title Case becomes sentence case, keeping acronyms (IPA, BBQ), the standard list's proper nouns and words with inner capitals. Product review starts a new product's name with the short title and notes the page title it came from, with "Use the full title". The Add product drawer offers "Shorter: …" when a typed name repeats the brand or pack (`GET /products/short-name`). Existing names change only through the guided cleanup (#349). For produce, the short name also drops a leading "Fresh" and a trailing ", 1 ct" (#371, 1H).

**"Already in your catalog" on every create (#348).** Every way of creating a product checks first: the Add product drawer, a receipt line resolved to a new product, and To identify's bulk naming. Active products whose names share enough trigrams with the new one are compared by the sameness rules (04 §2P), across all ingredients. A *same* product refuses the create with `409 product_exists`, listing it and any other sizes or variants. The form shows "Already in your catalog" with "Use this one" on each and "Create anyway", which resends with `allow_duplicate`. Proposal review asks "It's a new product" once before accepting a new product whose match candidates include a *same* one.

Duplicate products are merged rather than deleted (#179). "Merge into…" on a product page chooses the product to keep and previews the merge before it is confirmed: what moves (prices, codes, store pages, photos and receipt wordings), whether the two packs are in different units (the kept product's pack stays), and how many of the duplicate's prices are in another dimension and wait on a density. Price observations are facts and are not moved; the duplicate becomes inactive with `merged_into` set, and the price views report its prices under the kept product (02). Everything else that names the duplicate and may change moves in the same transaction. The duplicate's page then says "Merged into {product}" with a link, so old links still resolve. A merge can't be undone from the UI.

**Possible duplicates (amendment, 2026-10-08).** The catalog looks for duplicates it already holds, so a merge doesn't depend on someone noticing. Pairs of active products whose names are similar by trigram are compared with the sameness rules of 2P, and only pairs it calls *the same product* are offered. A different size or a different variant is never offered; a product with no pack recorded agrees with any size, so it can pair with more than one. The count appears as one row in Needs you, "3 possible duplicate products", and leads to a section of the Products page that shows each pair side by side, with name, brand, pack, ingredient and main photo. Each product of a pair offers "Keep this one", the merge above with that product to keep and the other merged into it, and the pair offers "Not the same", which is remembered for that pair (`product_distinct_pair`, 02) so it is never offered again. Nothing is merged without a person.

The receipt naming pass's same-product check (2I, `product_exists`) compares names by the same name key, so letter case, trademark signs and a printed size no longer hide a duplicate.

A bridge editor on the ingredient page shows the density and every named measure with its source and confirmation state, lets the user add a measured value (for instance after weighing a cup of flour), and offers a small test bench: enter a quantity and unit, see the canonical result and the provenance, or see the typed failure. This bench is how a person builds trust in the conversion library.

### Acceptance criteria

13. An ingredient can be created with only a name and is immediately usable by a product; names are unique case-insensitively and the API returns a specific error code on collision.
14. A product can be created, along with a new ingredient, from a single form submission, and the whole operation is transactional.
15. The typeahead endpoint returns ranked matches across name, brand, ingredient name, and exact barcode, responds in under 100 ms at the 95th percentile against a seeded catalog of 5,000 products, and ranks an exact barcode match first.
16. Pack quantity and pack unit are both present or both absent, enforced in the database and reported clearly by the API.
17. With the USDA table loaded, creating an ingredient named "all-purpose flour" offers at least one density suggestion; with the table absent, the form works and offers none.
18. Accepted suggestions are stored with their source and as unconfirmed, and confirming one is a distinct, recorded action.
19. The bridge test bench returns the same result as a direct call to `convert` for the same inputs, including failures.
20. Deactivated ingredients and products disappear from typeahead but remain resolvable by identifier.
103. (#179) Merging A into B leaves B with A's prices (through the views, normalized against B's pack and density), store pages, codes, photos and receipt aliases, while every `price_observation` row still names A. A becomes inactive with `merged_into = B` and its page says "Merged into B"; a later receipt line matching A's alias resolves to B; recommitting a purchase whose line moved to B voids nothing.
104. (#179) A merge is one transaction: a failure partway leaves both products and everything that names them unchanged. A preview writes nothing. Merging a product into itself, into a merged or inactive product, or merging one already merged is refused with a specific code, and a merged product can't be reactivated. Merges stay one level deep.
105. (#179) The preview reports both packs' units and counts the duplicate's prices in a mass or volume unit of another dimension than the ingredient's canonical unit that won't compare without a density; a count price ("1 each") is priced through the kept product's pack and is not counted.
106. Two active products that 2P calls the same appear as one possible-duplicate pair, and Needs you counts them. Two products that differ only in pack size, or only in a distinguishing word, never appear. Inactive and merged products never appear.
107. "Not the same" records the pair once, in either order, and the pair is never offered again; merging either product removes the pair from the list.
108. The naming pass reports a product as existing when its name differs from an existing one only by letter case, trademark signs or a printed size.

## 1D — Vendors, locations, and kitchens

Provide management of kitchens, vendors, and vendor locations. A kitchen is created by placing a pin. A vendor has a kind and a price scope. A location belongs to a vendor, sits at a place, and may have a parent location, which is how a stall belongs to a market; a stall with no hours of its own inherits the market's.

Locations can be created in three ways. The first is by dropping a pin on the map and typing a name, which is the path for roadside stands and anything OpenStreetMap does not know. The second is by coordinates supplied by a client, which is how the future capture app will create a stand from where the phone is standing. The third, available when `ENABLE_OVERPASS` is true, is adoption from OpenStreetMap: for a chosen kitchen and radius, the server queries Overpass for food-related shops and marketplaces, presents them as candidates, and lets the user adopt the ones they actually use. Adoption creates the vendor if needed, creates the place and location, and stores the OSM identifier, name, address, and opening hours. A later refresh action updates hours from OSM for adopted locations without overwriting fields the user has edited. The candidate query covers supermarkets, greengrocers, butchers, seafood shops, bakeries, delicatessens, cheese shops, farm shops, and marketplaces, and its results are cached so that browsing candidates does not repeat the query.

Opening hours are stored in OpenStreetMap `opening_hours` syntax, which expresses weekly schedules, exceptions, and seasonal ranges in a single string. The server validates the string on save using an established parser library and exposes an `is_open_at(location, instant)` service function and an API filter built on it. The location form offers a simple builder for the common cases (daily hours, a weekly market, a seasonal stand) that writes the syntax for the user, with the raw string available for anything unusual.

Each location defaults its kitchen to the nearest one by geodesic distance, which the user may override or clear.

### Acceptance criteria

21. A kitchen, a vendor, and a location can be created entirely by map interaction and a name, without typing an address or coordinates.
22. A stall created under a market reports the market's opening hours when it has none of its own, and its own when it does.
23. Invalid `opening_hours` strings are rejected on save with a message that identifies the problem; the strings `Mo-Fr 08:00-21:00; Sa,Su 09:00-20:00` and `Apr-Oct Sa 08:00-13:00` are accepted and evaluate correctly for instants inside and outside their ranges, including across a daylight-saving boundary in the `America/Los_Angeles` zone.
24. With Overpass enabled, candidates within a radius of a kitchen are listed, adopting one creates vendor, place, and location in one transaction, and adopting the same OSM object twice is refused.
25. With Overpass disabled, which is the default, no outbound request is made by any code path, verified by a test that fails on any network access.
26. Refreshing an adopted location updates its hours from OSM but preserves a name the user has changed.
27. A new location's kitchen defaults to the nearest base and can be cleared.
28. Setting a vendor's price scope to `chain` is reflected in the vendor's API representation and is covered by a test that Phase 2's `offer_latest` view will rely on.

## 1E — The map

Render vendor locations and kitchens on a MapLibre map backed by a PMTiles extract of Southern California served from `data/tiles/` by the `web` container. Document in the repository how to obtain or cut the extract; the file itself is not committed. If no tiles file is present the map falls back to a plain background with pins still placed correctly, and the UI says that tiles are missing, so that a missing download never blocks the rest of the system.

Pins are distinguished by vendor kind using both colour and shape. A filter narrows by kind, by kitchen, and by "open at", which defaults to now and accepts any date and time; it removes locations known to be closed at that instant and keeps locations whose hours are unknown, marked as such. Selecting a pin shows the location's name, vendor, hours in readable form, and whether it is open at the chosen time; in Phase 2 this panel gains price information. Stalls are reachable by selecting their market. The map is usable on a phone: pins are large enough to tap and the detail panel does not cover the whole map.

### Acceptance criteria

29. With a tiles file present, the map renders Southern California with no request to any external origin, verified in a browser test by asserting on network activity.
30. With no tiles file present, pins still render at correct relative positions and the UI states that tiles are missing.
31. Filtering by "open at" a time when a seasonal market is closed hides it, and at a time when it is open shows it.
32. Vendor kinds are distinguishable without relying on colour alone.
33. Selecting a market lists its stalls, and selecting a stall shows its inherited or own hours.
34. On a 390-pixel-wide viewport, a pin can be selected and its detail read without horizontal scrolling.
35. The map shows OpenStreetMap and Protomaps attribution whenever tiles or adopted OSM data are displayed.

## 1F — Vendor interchange and enrichment

Added 2026-09-29 after a /devex-review found the household's vendor list held little beyond names and pins: no addresses, phones, websites or OpenStreetMap links, and no store codes. Receipt matching needs those facts (#86). This section adds a file format for vendors, export and import, and a way for an outside tool to propose missing facts that a person then accepts. A separate public repository, `kitchen-erp-vendors`, holds contributor-facing store facts under the ODbL; this application imports from it and exports to it, and never pushes to it.

**Privacy comes first.** A household's list of the stores it visits is personal data even with every household field removed (SECURITY.md). So:

- **Two export modes.** `household` exports everything the household holds about its vendors, for moving between deployments or as input to a tool the household controls. `public` exports only what is safe to contribute:
  - It leaves out notes, kitchens, stop overheads, the `active` flag, internal ids, and anything derived from purchases, receipts or visits: last visits, and `receipt_identifiers`, which are learned from the household's own receipts.
  - It includes only locations marked `publishable` or linked to an OpenStreetMap object, and never stands, whose pin may be someone's home.
- **The file is a contribution candidate.** A person reads the public export and opens the pull request to the public repository themselves.

**Linking to OpenStreetMap.** Adoption (1D) creates a new location, so an existing location could never gain its OSM facts. A location can now be linked to an OSM object:

- `POST /api/v1/vendor-locations/{id}/link-osm` takes `{osm_type, osm_id}` from the candidates near the location's pin, and records the id and the `osm_*` snapshots.
- A linked location refreshes like an adopted one.
- The candidate query also captures `phone`, `website`, `brand` and `brand:wikidata` from OSM tags.
- This is subject to `ENABLE_OVERPASS` and makes no request when it is off (criterion 25 still holds).

**Remembering a store code.** When a reviewer confirms a receipt's location and the header read a store identifier that the location does not have, review offers "Remember store code {code}". Accepting it appends the code to the location's `receipt_identifiers`, so the next receipt from that store matches on it. Nothing is added without that click.

**Provenance.** Vendors and locations carry `field_source`, which records for each field where its value came from:

- `source` is `osm`, `observed`, `import`, or `enriched:<tool>`;
- `ref` is an OSM object or a source URL;
- `checked_at` records when the value was checked;
- `imported` is the value an import, a refresh or an accepted suggestion last wrote.

This generalises the rule refresh already follows: a field is overwritten only while it still equals the value last written from that source, so a person's edit always wins. The `osm_*` snapshot columns stay as they are.

### The format: `kitchen-erp-vendors/1`

One schema, written as YAML or JSON; the file extension or the `Accept` / `Content-Type` header chooses. YAML is read with a safe loader only, aliases are refused, and files over 5 MB are refused. Coordinates and every other number that is not an integer are strings, and a float anywhere is rejected.

```yaml
format: kitchen-erp-vendors/1
license: ODbL-1.0
source: {name: "…", exported_at: "2026-09-29T12:00:00Z", mode: public}
vendors:
  - key: invented-mart                # stable across exports and repositories
    name: Invented Mart
    kind: chain                       # chain | independent | market | stand
    price_scope: location             # chain | location
    website: https://example.test
    brand: Invented Mart
    wikidata: Q000000
    sources: {website: {source: "enriched:tool", ref: "https://…", checked_at: "…"}}
    locations:
      - key: invented-mart/elm-st
        name: Elm St
        lat: "33.61234"
        lon: "-120.52345"
        address: "…"                         # one line, as stored and as the edit form takes it
        phone: "+1 555 0100"
        opening_hours: "Mo-Su 08:00-21:00"
        osm: {type: node, id: 123}
        parent: null                  # another location's key, for a stall
        sources: {address: {source: osm, ref: "node/123", checked_at: "…"}}
    household:                        # household mode only
      id: "…"
      notes: "…"
      active: true
      locations:
        invented-mart/elm-st: {id: "…", home_base: "Home", stop_overhead_min: 5, active: true, receipt_identifiers: ["0123"]}
```

### Export and import

- **Export.** `GET /api/v1/vendors/export?format=yaml|json&mode=public|household` and `kerp export vendors --format --mode --out`.
- **Import.** `POST /api/v1/vendors/import?dry_run=` and `kerp import vendors --from PATH [--dry-run]`.
- **Matching.** Import matches each vendor and location in this order:
  1. by key;
  2. by OSM type and id;
  3. by vendor name (case-insensitive), then a location of that vendor within 150 m whose name is similar.

  Two or more matches at one step is ambiguous: reported, never guessed.
- **Writing fields.**
  - A field is written only when it is empty or still equals `field_source.imported`. Otherwise it is a conflict: left alone and listed.
  - Household fields are written only from a household-mode file.
  - A kitchen is matched by its name. A name with no matching kitchen is reported as unresolved and the location keeps its nearest-base default; import never creates a kitchen, because a kitchen is where someone lives.
  - Nothing is deleted.
- **Report.** Import returns `{created, updated, unchanged, conflicts, unmatched}` with each field's old and new value. A dry run is the same code rolled back. A malformed file is `422 bad_export`.

### Suggestions from an outside tool

- **Scoped tokens.** An API token may be limited to scopes. A session, or a token with the scope `*` (every existing token), keeps full rights.
  - `vendors:read` may read the **public** export and nothing else. The household export and every other vendor and location route are `403` to it, because those return notes, kitchens, visits and store codes. A tool addresses suggestions by the keys in the public export.
  - `vendors:suggest` may only post suggestions.
- **Posting suggestions.** `POST /api/v1/vendor-suggestions` accepts a batch of proposed field values, each with a target (vendor or location, by id or key), a field, the value it expects to replace, the proposed value, a required `source_url`, optional evidence (plain text, at most 1,000 characters), the tool's name and version, and a confidence (a decimal string).
  - Fields are a closed set: `website`, `brand`, `wikidata`, `phone`, `address`, `opening_hours`, `osm`, `name`, `price_scope`.
  - Each value is validated as the edit form validates it: opening hours by the parser, URLs as http or https, OSM type and id by their rules.
  - A duplicate of a pending suggestion is collapsed.
  - Posting never changes a vendor or location.
- **Suggestions are append-only.** A suggestion's proposal cannot be changed: the runtime role may update only its decision columns, and a trigger refuses anything else. Its status is pending, accepted, rejected or stale.
- **Review.** Pending suggestions become one inbox row, and a person accepts or rejects them per field or all at once. Accepting checks that the field still holds the value the suggestion expected; if it changed, the suggestion is stale and is applied only on an explicit override. An accepted value is written with its provenance (`enriched:<tool>`) in one transaction.
- **What a tool may send outside.** The reference enrichment tool lives in the public repository, not here. It works from the public export and sends a model only public facts: vendor and branch names, city or region, OSM ids, public coordinates and current public values, one vendor at a time. It never sends kitchens, notes, purchases or receipt text, and it drops values from sources whose terms are incompatible with the ODbL.

### Receipt matching uses the new facts

The header stage already reads the printed phone and address. When the vision transcriber left the header out, the phone may come from the second transcript instead (04, 2O; #488). `match_location` scores a phone match (digits only, a country code on one side allowed) like a store identifier, but only when the number belongs to exactly one active branch of its vendor: a number several branches share adds nothing and is recorded as `phone_shared`. Address similarity (trigram, 0.4 or better) counts alongside name similarity (weight 0.6 × similarity). With no phone or address on either side, ranking is exactly what it was. Branches of a chain then stop tying, which is what #86 asks for. In review, each candidate chip shows its branch's saved address.

### Acceptance criteria

60. An existing location can be linked to an OSM object near its pin; a refresh then fills its address and hours, and a name the user changed survives. With Overpass disabled, linking is refused and no request is made.
61. Confirming a receipt's location offers to remember a store code the location lacks. Accepting it appends the code, and the next receipt printing that code is matched to that location without a click.
62. A public export contains no household field, no receipt identifier, no stand, and no location that is neither publishable nor linked to OSM, verified by a test that scans every key in the document. A household export contains the household block.
63. The same export written as YAML and as JSON parses to equal documents, with every coordinate a string.
64. Importing a file twice reports `0 created, 0 updated` the second time.
65. A field the user edited after an import is reported as a conflict by the next import and left unchanged.
66. Import matches by key before OSM id before name and proximity, and reports an ambiguous match instead of choosing.
67. A file with a float coordinate, a YAML alias, an unknown format, or over the size limit is refused with `422 bad_export`, and a dry run changes nothing.
68. A `vendors:read` token gets the public export and `403` from the household export and from every other vendor and location route; a `vendors:suggest` token can post suggestions and cannot read or change a vendor.
73. Importing a household file on a deployment without its kitchens reports each unmatched kitchen name, and creates none.
69. A malformed suggestion batch is `422`; posting a valid batch changes no vendor; an attempt to update a suggestion's proposal is refused by the database.
70. Accepting a suggestion writes the value and its provenance; accepting one whose field changed since it was proposed marks it stale.
71. Pending suggestions appear as one inbox row and leave the inbox once decided.
72. On synthetic receipts from a chain with three branches, the branch whose phone is printed is chosen without a click.

## 1G — Ingredient vocabulary

Added 2026-09-30 from a design-session handoff (`12-ingredient-vocabulary.md` keeps the record) and its CEO, engineering, design and outside-voice reviews. Ingredient names drift: "scallions", "green onions" and "scallion" end up as three ingredients with three price histories, and none has a USDA reference. This sub-phase gives each identity one canonical ingredient that any of its spellings reaches, a standard list to start from, and USDA references and suggestions reviewed by a person. Recipe work (extracting names from `cooklang-recipes`, conforming, linting) belongs to Phase 3 (`07`). The application never writes to the recipes repository.

**Naming rules.** These rules apply to the standard list, to review, and to anything that later proposes names:

1. Culinary word order, lowercase: "yellow onion", "ground cumin", "parmesan". Proper nouns keep their capitals (Parmigiano-Reggiano, Italian sausage).
2. The natural recipe form of the noun: singular for count nouns (egg, onion), plural only where a cook writes it (green beans, almonds). Other inflections are spellings of the same ingredient.
3. A form that changes what you buy is its own ingredient: garlic and garlic powder; whole and ground cumin; dried and canned beans; salted and unsalted butter; sesame oil and toasted sesame oil.
4. Prep belongs in a recipe's note, not the name: garlic, not minced garlic.
5. Cooking state is not identity. The USDA reference points at the raw or dry record, meaning what you buy and weigh.
6. Brands never appear in ingredient names; they belong on products.

Ingredients stayed flat in 1G. Since 2026-12-29 an ingredient can be a kind of another, in one level (#525; `07`, 3D).

**Spellings.** `ingredient_alias` (`02`) holds every other spelling of an ingredient: synonyms, generated plurals, and legacy names left behind by a rename or merge. The canonical name is never a spelling row. One versioned normalizer in `app/catalog/names.py` makes the key. A plural generator writes the plural of the last word of each name (s, x, ch and sh take es; a consonant before y becomes ies; an uncountables list is left alone). A generated form that another ingredient already has is skipped and logged, never an error; a spelling a person types that another ingredient has is refused with `409 alias_taken`. `kerp ingredients check` lists skipped plurals, ingredients without a USDA reference, and USDA references absent from the loaded release, and preferred USDA references whose record doesn't look like the ingredient.

**Names are conformed when created (#345).** A name typed for a new ingredient, or a rename, is brought to the naming rules by `app/catalog/conform.py`. Characters are tidied as product names are. The name is lowercase, except the proper nouns the standard list writes with a capital ("Dijon", "Thai", "New York"). A form word after a comma goes in front ("okra, frozen" becomes "frozen okra"), and a USDA-style meat name becomes the standard name it matches or reads meat first ("goat, shank" becomes "goat shank"). The form shows "Will be saved as …" with the reasons and "Keep “…”", which sends `keep_name: true` and saves the name as typed. `GET /ingredients/conformed-name` gives the preview. It also drops a leading brand the household knows, from the brand dataset or its products' brands; the server applies every other rule on its own. The Add ingredient drawer offers standard-list entries for the typed name, and choosing one creates from the entry. The matcher folds spelling variants (chile, chili, chilli; yogurt, yoghurt) in `names.SPELLING_GROUPS`, so "fresno chilies" meets the standard entry "Fresno chile". The ingredient file import and the link page's rename keep names as given.

**USDA references must fit (#343).** `app/catalog/usda_fit.py` says whether a USDA record names an ingredient's food: it *fits* when the record names the ingredient's head noun (singular or plural, or a listed cook's synonym such as "catsup" for ketchup) and no form the ingredient doesn't name (a powder, ground, cooked, sun-dried); it is *doubtful* when it names the food in another form, or names another of its words but not its head; it is a *misfit* when it never names the food. A head that only names a part, shape or the form it is sold in ("chops", "greens", "buns", "pods") gives way to the word before it (pods amended 2026-11-14, #517). Nothing is matched by spelling similarity, so "water" never meets "watermelon". Every standard-list reference fits its record, checked in CI against a fixture of the descriptions. An ingredient file's USDA id becomes the preferred reference only when it fits; otherwise it is kept as a non-preferred reference and the import report says why. The recipe USDA tier never offers a misfit and offers doubtful records after the ones that fit.

**USDA import.** `kerp import usda --path <dir>` loads a local, unzipped FoodData Central CSV download in one transaction with one skip report, replacing the previous load. `kerp import usda-portions` stays as an alias. It checks each file's required columns first and exits naming the file and column that are missing. It records the release date. Alongside the portions table of 1C, it loads `fdc_food` for the Foundation, SR Legacy and FNDDS survey foods, with a usage count: how many FNDDS survey foods use each one as an input, found through `input_food`, `sr_legacy_food` and the FNDDS ingredient code table. USDA suggestions rank by that count, so "Onions, raw" comes before "Onions, dehydrated flakes". When the download has `food_component.csv`, each food also gets its refuse percentage, which the ingredient form offers as the yield (`12` §4, `07` 3D; added 2026-10-16). FoodOn identifiers and USDA attributes are not imported (Phase 3).

**The standard list.** `backend/app/catalog/standard_ingredients.yaml` is a tracked, reviewed list of common household ingredients. Each entry has a key, a lowercase name, a category from the nine display keys, a canonical unit, other spellings, an optional USDA reference, and optional named measures. An entry may name the one it is a kind of (`parent`, #525). Dried and canned beans are separate entries; lemon zest is a measure on lemon, while lemon juice, like lime juice, is an entry in millilitres (Tier F), and bottled lemon juice is its own entry; coffee, wine, beer and common spirits are included. Its USDA references point at raw or dry records, chosen by a person with a helper that reads `fdc_food`. USDA food group names map onto the nine category keys in `app/catalog/categories.py`. CI checks the file's structure; `kerp ingredients check` checks its references against the loaded release. The list only offers names: it seeds nothing into the catalog. It grows in reviewed tiers: Tier A holds the foods USDA's survey recipes use most (about 9 or more uses once variants are collapsed); Tier B adds the band below that, kept to things a household buys and cooks with, plus common staples the survey data underweights; Tier C adds the staples of the cuisines US households cook that the survey data barely sees (mushroom and potato varieties, Asian greens, cheeses, cooking fats, specialty flours and noodles, cuts, more spices). Produce from USDA's Seasonal Produce Guide is added too (#111). Tier D adds whole kinds of food a household buys that the earlier tiers missed, built from public food categories rather than from any household's purchases (#188): cured meats and charcuterie, East and Southeast Asian pantry staples, Mediterranean and Middle Eastern sauces and spreads, fresh and soft cheeses, snack foods, and the meat cuts and produce the list lacked. Spanish chorizo, dried figs, tteok and corn chips are entries of their own; "deli ham" is a spelling of ham, "light soy sauce" of soy sauce, "sambal" of sambal oelek and porterhouse of T-bone steak; the bare words "rice cakes" and "goat" are no entry's spelling; dashi is the stock, in millilitres. A bare word that could mean several entries ("bell pepper", "winter squash", "lettuce") is no entry's spelling, so typing it lists them all; "yam" stays a spelling of sweet potato, as US stores label it; lima beans are the fresh or frozen entry; pomegranate and corn on the cob are counted each, with pomegranate arils a note rather than a measure. Corn on the cob takes USDA's raw sweet corn record, whose portions are ears, and the spelling "sweet corn"; corn kernels reference the frozen kernels record instead, the one exception to raw or dry, because that is how loose kernels are bought. Tier E (#350) adds 52 everyday groceries the earlier tiers missed, again from public grocery categories. They are frozen vegetables, fruit and desserts; canned vegetables, soups and fruit; salad greens and blends; bouillon cubes and stock concentrate; baking mixes; breads; and everyday drinks. A frozen food references USDA's frozen, unprepared record, as corn kernels do. An entry carries no USDA id when USDA has no fitting record for it (salad blends, coleslaw mix, stock concentrate, sparkling water, apple cider, manchego, crushed tomatoes, canned peas, chipotles in adobo), or when its only record is already another entry's (baby kale, frozen mango), since no two entries share a USDA id. Frozen corn, romaine hearts and whole peeled tomatoes are spellings of corn kernels, romaine lettuce and canned tomatoes. Every USDA id a tier adds must fit its entry (#343). Tier F adds the bar: the spirits, wines, liqueurs, bitters, syrups, juices, mixers and garnishes that Drinks International's 2026 list of the 50 bestselling classic cocktails calls for. A bottle only one maker produces keeps the name bartenders use (Campari, Aperol, Angostura bitters, Lillet Blanc, green and yellow Chartreuse), and a generic word is its spelling ("aromatic bitters"); orange liqueur and coffee liqueur stay generic, with triple sec, Cointreau and Kahlúa as spellings. Styles are entries of their own: bourbon, rye whiskey, Scotch whisky, dark rum, sweet and dry vermouth, sparkling wine and prosecco; white and light rum are spellings of rum, champagne of sparkling wine. Syrups made at home (simple, honey, raspberry) are entries too, because a recipe cannot yet name another recipe. The bare words "vermouth", "maraschino", "Chartreuse", "bitters" and "rye" are no entry's spelling, and cream of coconut is not coconut cream. A style whose only USDA record is its spirit's (bourbon, dark rum) carries none. Tier G adds the baking pantry for cookies, pies, cakes and breads, from public baking references: whole spices, pie spice blends, extracts and flower waters, specialty flours (pastry, rye, oat, 00, high-gluten), instant yeast, vital wheat gluten, diastatic malt powder, Dutch-process cocoa, dark chocolate, baking chips, decorating sugars, golden and dark corn syrup, pie thickeners and crusts, sea salt and flaky sea salt. A whole spice is an entry of its own (whole cloves, whole nutmeg, cinnamon sticks, allspice berries, green cardamom pods, black and white peppercorns, coriander seed), separate from the ground one, and carries no USDA id when USDA's only record is the ground form's. A bare spice word means the ground spice: "cinnamon", "nutmeg" and "cloves" are spellings of the ground entries, as "allspice" already was. Four bare staples are named exceptions to the bare-word rule, because a recipe means one thing by each: "sugar" is granulated sugar, "flour" all-purpose flour, "butter" unsalted butter and "yeast" active dry yeast. A more specific entry still wins (peanut butter, almond flour, instant yeast), and a word naming another food blocks the bare match (apple butter). "Pie crust" is no entry's spelling: frozen and refrigerated pie crust are both entries. Tier H adds what a household's own recipe collection calls for that the earlier tiers lacked, found by `kerp recipes vocabulary`: Latin seasonings (adobo, sazón), Thai seasoning sauce, seafood boil seasoning, granulated garlic, pink curing salt, deli mustard, sherry vinegar, verjus, colatura, lemon olive oil, pistachio paste, glutinous rice flour, long pepper, avocado leaves, jarred peppers (pickled cherry, piquillo), Castelvetrano olives, dried black-eyed peas, duck legs and duck fat, lamb loin, veal stock, deli roast beef, nduja, focaccia, laffa, youtiao and potato sticks. A cut is an entry beside its animal (duck legs beside duck), and carries no USDA id when its only record is the animal's. Jarred peppers are named for the jar ("cherry peppers" is a spelling of pickled cherry peppers), and "pink salt" is no entry's spelling, because it usually means Himalayan salt, not the cure. House preparations a restaurant recipe makes for itself (a coffee vinegar, a chicken glaze) are not entries. Tier I adds what the recipe collection's three addition passes call for: whole turkey, American cheese and processed cheese, stracchino, kefalotyri, ladyfingers, cornflakes, potato flakes, instant vanilla pudding mix, matzo ball mix, mixed dried fruit, applesauce, apple juice, lemon soda, boiled cider, non-diastatic malt powder, basmati rice, black sesame seeds, Chinese sesame paste, Thai soybean paste, ssamjang, fish balls, garlic chives, epazote, garam masala, Italian seasoning and poultry seasoning; sparkling sugar becomes a spelling of sanding sugar. A near neighbour that does not swap is its own entry with a note naming the one it is not (garlic chives and chives, Chinese sesame paste and tahini, non-diastatic and diastatic malt powder). A flavour or a shape stays a recipe note on its entry (`@jam{}(apricot)`, `@dried pasta{}(penne)`). Tier J adds what the top recipes of 2024 to 2026 call for: banana pepper, Scotch bonnet, pepperoncini, green tomato, new potatoes, fresh coconut, Brazil nuts, yellow and brown mustard seed, dill seed, sumac berries, goose fat, jelly, crisp rice cereal, vegetable broth, lo mein noodles, bolillo rolls, limoncello and hard cider. A bare "mustard seed" is the yellow one, and black mustard seed is a spelling of the brown. Each tier is reviewed by the household in its own pull request.

**Finding an ingredient.** One `search_ingredients` service matches ingredient names and their spellings, active ingredients only. It ranks an exact name or spelling first, then prefixes, then trigram similarity, and returns one row per ingredient. `GET /api/v1/ingredients/search?q=&include_standard=` exposes it, and the search palette uses it without standard names. With `include_standard=true`, standard-list entries the catalog doesn't have yet (no ingredient has their key as its slug) follow the catalog matches. The ingredient picker asks for them only where it may create an ingredient. `GET /api/v1/ingredients`, the paged list, is unchanged.

**Creating from the standard list.** Choosing a standard name in the picker creates nothing until the form saves. On save, `IngredientCreate.standard_key` creates the ingredient, its spellings, its USDA reference and its measures in the form's own transaction, with the standard key as its slug and `reconcile_state = linked`. A taken name returns `409 ingredient_name_taken`; an unknown key returns `422 unknown_standard_entry`. Measures from the list are stored as `source = usda` or `manual` and unconfirmed.

**Linking existing ingredients.** Ingredients created before 1G start `unreviewed`. So does an ingredient typed in later (not chosen from the list) whose name a standard entry matches; one that no entry matches starts `not_applicable` (#189). The likely standard name comes from one pure matcher, `app/catalog/standard_match.py`. It splits a name into a head noun and qualifiers: the last word, or the first part's last word when the name is written the USDA way, noun first ("butter, unsalted"). An entry matches on an exact name, spelling or plural. Otherwise it matches when its head noun is the name's (singular or plural), every one of its qualifiers is among the name's, and the name's other qualifiers only describe how the food was bought ("organic", "large") or how a cook readied it ("sliced", "freshly", the recipes' prep words; #463). "fine" and "toasted" count as readying only for a head no entry's name splits by them, so "fine salt" is salt while "toasted sesame oil" keeps its own entry. "ground" and "whole" always count, because a food's ground and whole forms can sit under different heads (black pepper, black peppercorns). The recipe cascade asks without the readying words, because its prep tier keeps them as the line's note. A hyphen reads as a space on both sides, so "all purpose flour" meets "all-purpose flour" (#462); stored names keep their hyphens. The most specific match wins, and two equally specific matches offer nothing. It never guesses by similarity: "wine vinegar" is offered no vinegar rather than the wrong one (#188). `kerp ingredients recheck` puts `not_applicable` ingredients that a standard entry now matches back to `unreviewed`, for ingredients typed in before #189 and for names a later list or matcher learns; nothing is linked by it. A link page (`/catalog/ingredients/link`, reached from an inbox row, with no nav item) pairs each with its likely standard name and USDA food. Per row, a person can:

- **Link**: take the standard name, slug, spellings and USDA reference. A name that changes is kept as a `legacy` spelling.
- **Rename**: give the ingredient a new name. The old name is kept as a `legacy` spelling.
- **Skip**: leave it as it is. Skipped rows can be reopened.

`GET /api/v1/ingredients/link/summary` returns the counts of rows to review and skipped rows for the page and the Ingredients list.

**Unit drift (#527).** A link keeps the ingredient's unit, so an ingredient can end up linked to a standard entry measured in another one (whiskey in g, its entry in ml), and its prices fail to normalize. Linking such a row says "The standard list measures this in ml; this ingredient is in g" with the switch as a follow-up; Tidy the catalog lists every such ingredient (kind `unit_mismatch`), Needs a bridge links its rows there instead of offering "Measure in ml instead", and `kerp ingredients check` prints "Unit differs from the standard list: N". The switch (`services/unit_switch.py`) keeps every measure that still converts, rewritten in the new unit, drops the rest, adds the entry's missing measures, then changes the unit, which renormalizes the prices and recomputes the recipes, all in one transaction. It is `sure` only when nothing drops and every recipe line stays priced and convertible; otherwise it is a guess whose consequences (each dropped measure, marked when entered by hand, and each recipe line left without a price or unconvertible) are confirmed first. `GET`/`POST /api/v1/ingredients/{id}/unit-switch` serve the link page and Needs a bridge, and switch even when the suggestion was skipped in Tidy the catalog.

**A product under a broader ingredient (#525).** Tidy the catalog offers to move a product whose name names a more specific standard entry than its ingredient (kind `product_move`): "Bourbon Whiskey" under whiskey goes to bourbon. An entry is more specific when one of its forms has the head noun of one of the ingredient's forms and a strict superset of its qualifiers (`app/catalog/specificity.py`); standard-list spellings carry the relation where a name alone doesn't ("prosecco sparkling wine", "curaçao orange liqueur"). The most qualifiers wins and a tie offers nothing. Each move is a guess, listing the recipe lines of the old ingredient that would lose their only price and the lines pinned to the product, whose pins stay. When the new ingredient is already a kind of the old one, its lines keep their price and none is listed.

**A kind of a broader ingredient (#525, 2026-12-29).** A standard entry may name its `parent`, the entry it is a kind of (bourbon's is whiskey, red onion's is onion). The pairs are reviewed by hand, in one level and one unit, and only where a recipe that names the parent is well served by the kind: names alone would make almond butter a kind of butter. When the household has both and neither is linked elsewhere, Tidy the catalog offers the link (kind `ingredient_parent`), always one at a time, since it changes what recipes cost (`07`, 3D). The parent can also be set on the ingredient's page.

**Accepting one (#525, #527).** A single move or switch is accepted against the consequences the page showed: the request sends each suggestion's `fingerprint`, the row is locked, and the suggestion is built again. Error codes: `cleanup_gone` (409: no longer offered, or skipped), `cleanup_changed` (409: the consequences changed; `details.suggestion` carries them now), `cleanup_failed` and `unit_switch_failed` (500: nothing changed). An apply's `results` carry the counts for the Notice: prices renormalized, recipes recomputed, measures dropped and rewritten.

**Possible duplicate ingredients (#346).** `services/ingredient_duplicates.py` pairs active ingredients that look like one food entered twice, with reasons:

- *same USDA food*: they share a preferred USDA reference that fits both names, so a wrong link never pairs two foods;
- *same standard entry*: the matcher gives both the same entry;
- *same name*: conformed, and with the last word's plural and spelling variants folded, the names read the same;
- *similar name*: a spelling slip, one word each differing and those two nearly alike.

A variety ("purple kohlrabi" beside "kohlrabi") or another food ("pear vinegar" beside "plum vinegar") is never paired. The pairs head the link page with "Keep this one" on either side, which opens the merge below with the other's name kept as a spelling. The standard-linked one, or else the one with more products, is suggested. "Not the same" is stored in `ingredient_distinct_pair` (0055) and never offered again. A Needs you row counts them.

**Merging.** When a Link or Rename would give an ingredient a name another active ingredient already has, the page offers a merge instead. The person picks which ingredient survives, defaulting to the one with more products. The merge runs in one transaction with a single commit:

1. The loser is renamed "<name> (merged into <survivor>)", then flushed, because the unique name index covers inactive rows.
2. The survivor takes the standard name and slug, then is flushed.
3. Products move to the survivor. The loser's spellings and references move, and its old name becomes a `legacy` spelling of the survivor.
4. Named measures the person ticked are copied; they are pre-ticked when the units share a dimension.
5. The loser is deactivated with `merged_into` set.
6. Every price of the survivor is renormalized in full, as a change of canonical unit requires (#102), through a flush-only normalize core.

A merge across canonical units is allowed. The confirmation names the unit change and how many prices will need a bridge, and those prices land in Needs a bridge.

**From an ingredient's own page (#211).** Duplicates keep appearing after the link list is cleared, so the ingredient page offers the same merge, through the same preview and merge requests. "Merge into…" picks the other ingredient from the catalog; the survivor defaults to that other ingredient and keeps its own name (the merge's target is the survivor's name), so a linked survivor keeps its standard name and link. "Link to standard name" runs Link from the page and offers the merge when another ingredient already has the name. A merged ingredient's response carries `merged_into`, and its page names and links the survivor. A merged ingredient can't be reactivated (`409 ingredient_merged`).

**USDA suggestions.** Once an ingredient has a USDA reference, its portions become suggestions reviewed on the Needs a bridge page (`10`). `GET /api/v1/usda/review` lists ingredients with unreviewed suggestions, grouped per ingredient. Suggestions are left out when they are densities for an ingredient that already has one, measures whose label (compared lowercase) it already has, or densities for an ingredient counted in `each`. An `each` ingredient with no measures to offer never appears. `POST /api/v1/usda/review/{ingredient_id}` takes `{density_portion?, measures[], skip}`. Accepted values go through the existing density and measure write paths as `source = usda` and trigger a recompute. Choosing them on this review is the person's check, so they are stored confirmed and do not wait again under Unconfirmed values; a recipe line's "Use it" (`mark_reviewed: false`, `10`) stores its one value unconfirmed (amended 2026-11-12). The request records `usda_reviewed_fdc_id`, so a reviewed ingredient leaves the list until its reference changes. There is no accept-all. If a density was set since the list was read, the request returns `409` with the current value. Each offer says whether it starts chosen: the cup density, otherwise the largest volume portion's, and the measures whose label starts with a volume unit or a plain size word (small, medium, large, extra, each, whole, piece, slice, clove, leaf). Labels such as "nlea serving" are offered unchosen. Densities are given to three significant figures, and a group gives `density_spread_pct` when its densities differ by more than 5%. A measure label's first word is made singular, and a label the ingredient holds in either form is not offered. `POST /api/v1/usda/review/{ingredient_id}/link` takes `{fdc_id}`: another food in the loaded release becomes the preferred reference (`422 unknown_food` otherwise), and `null` leaves the ingredient with none. A person chose it, so there is no fit check.

**Inbox.** Two kinds join the unified inbox (`09`):

- **Link**: "n ingredients to link to the standard list", while any are `unreviewed`.
- **USDA**: "n ingredients have USDA densities to review", once no ingredient is `unreviewed` or a linked ingredient has suggestions, and only when USDA data is loaded.

**Undo.** Merges are not undone in the app. The runbook in the README says to run `kerp backup` before `kerp import usda`, before linking, and before any downgrade.

### The file: `kitchen-erp-ingredients/1`

The household's vocabulary as a plain file, for moving it between deployments or sharing a list (#241). The database stays the source (ruling VC1); the file is its interchange. `kerp export ingredients --out PATH [--format json|yaml]` writes every ingredient, inactive and merged ones too. `kerp import ingredients --from PATH [--dry-run]` reads one. There is no API route.

The file follows the vendor file's reading rules (§1F), through the same module (`services.interchange`). It may be JSON or YAML, read safely with aliases refused, and no larger than 5 MB. Every number that is not an integer is a string, and a float anywhere is rejected. An unknown `format`, a repeated key or an unknown field is refused with `422 bad_export`, and nothing is written.

```json
{
  "format": "kitchen-erp-ingredients/1",
  "source": {"name": "kitchen-erp", "exported_at": "2026-10-07T12:00:00Z"},
  "ingredients": [
    {
      "key": "local.lantern-oats",
      "name": "lantern oats",
      "category": "pantry",
      "unit": "g",
      "density": {"g_per_ml": "0.41", "source": "usda", "confirmed": true},
      "yield_pct": "0.95",
      "perishability": "shelf_stable",
      "spellings": ["lantern rolled oats"],
      "fdc": [900001, 900002],
      "measures": [{"label": "1 cup", "qty": "41", "source": "usda", "confirmed": false}],
      "active": true
    }
  ]
}
```

- **Keys and spellings.** `key` is the slug: a standard-list key or `local.<name>`. `fdc` lists USDA FoodData Central ids, preferred first. `spellings` holds curated spellings and old names. Plurals are generated again on import.
- **What the file leaves out.** Nothing from purchases, prices, products, vendors or people.
- **Merged ingredients.** These carry `merged_into`, the key of the ingredient kept.

**Import.** Each entry is matched by key, then by name, then by a spelling. An entry that is merged in the file, or that matches an ingredient merged here, is skipped: merging is a person's act. Fields are written by the 1F edit-wins rule, kept per field in `ingredient.field_source` (migration 0033):

- **Written:** a field that is empty, or that still holds what a file last wrote there. A field never set by a file counts as the household's.
- **Kept and reported:** any other field that differs, as a conflict.
- **Created by the import:** such an ingredient counts as the file's own until a person edits it.
- **Additive only:** spellings, USDA ids and measures are added and never removed. A spelling another ingredient holds, a different preferred USDA id, or a measure of the same label with another quantity is reported as a conflict.
- **Never changed by an import:** names, active state and links to the standard list.
- **Prices:** a changed density or unit re-normalizes that ingredient's prices after the commit.
- **Dry run:** `--dry-run` rolls everything back and reports created, updated, unchanged, conflict and skipped entries.

### Acceptance criteria

74. The 1G migration applies and reverses cleanly. Existing ingredients get a unique generated slug and `reconcile_state = unreviewed`; a new ingredient typed in starts `unreviewed` when a standard entry matches its name and `not_applicable` otherwise (#189), and no generated slug equals a standard key.
75. The normalizer is pure and versioned, and property-based tests show it is idempotent, ignores case and accents in the key, and keeps in-word hyphens. The plural generator's table-driven tests cover each rule and the uncountables list.
76. A generated plural that another ingredient already has is skipped, logged and listed by `kerp ingredients check`; a typed spelling another ingredient has is refused with `409 alias_taken`. At most one reference per ingredient and system is preferred, enforced by the database.
77. `kerp import usda` on a synthetic FoodData Central fixture loads foods, portions and usage counts in one transaction, records the release date, reports skipped rows, and replaces an earlier load when run twice. A missing column exits non-zero naming the file and the column, and changes nothing. `kerp import usda-portions` still works, and the 1C USDA tests pass unchanged.
78. USDA food suggestions rank a food used by more FNDDS survey foods above a less-used one of similar text similarity.
79. The standard list validates in CI: unique keys and names, lowercase names except listed proper nouns, categories among the nine keys, canonical units among g, ml and each, and no spelling claimed by two entries.
80. `search_ingredients` finds an ingredient by its name and by any spelling, ranks exact above prefix above trigram, returns one row per ingredient however many spellings match, never returns an inactive ingredient, and answers in under 100 ms at the 95th percentile with 5,000 ingredients and their spellings.
81. With `include_standard=true`, a standard name appears only while no ingredient has its key as slug. Saving a product whose new ingredient came from the standard list creates the ingredient, its spellings and its USDA reference in the product's transaction; `409 ingredient_name_taken` and `422 unknown_standard_entry` leave nothing behind, and a discarded drawer creates nothing.
82. Linking an ingredient gives it the standard name, slug and reference and keeps a changed name as a `legacy` spelling; Rename does the same with a typed name; Skip and Reopen change only `reconcile_state`; the summary counts follow.
83. A merge in either survivor direction, including one where the survivor's id sorts first, moves every product, spelling and reference, keeps the loser's name as a spelling of the survivor, deactivates the loser with `merged_into`, copies only the ticked measures, and renormalizes every price of the survivor in the same single commit. A merge across canonical units sends the prices it cannot convert to Needs a bridge.
83a. (#211) A merge started from an ingredient's page uses the same preview and merge: the survivor keeps its name, and a linked survivor stays linked. The merged ingredient's response has `merged_into` set, merging into it is refused, and reactivating it is `409 ingredient_merged`.
84. The USDA review list never offers a density to an ingredient that has one or is counted in `each`, nor a measure whose label it has. Accepting stores `source = usda`, confirmed (amended 2026-11-12), recomputes affected prices, and removes the ingredient from the list; a density set since the list was read returns `409` with the current value.
85. The Link inbox row appears while any ingredient is unreviewed and leaves when none is. The USDA row follows the rule above and is absent when no USDA data is loaded.
86. `kerp ingredients check` reports skipped plurals, ingredients with no USDA reference, and references absent from the loaded release, and exits zero; it makes no change.
86a. An export imported into an empty catalog exports again unchanged, and importing the same file twice changes nothing the second time. A density a person edited after an import is kept and reported when a newer file differs, while an unedited field updates. A dry run writes nothing. A file with an unknown format, a float, a repeated key, an unknown field or a YAML anchor is refused with `422 bad_export` before any write. Merged entries are skipped, and vendor import behaves as before (#241).

## 1H — Product identity, kinds and listings

Added 2026-10-01 from a design-session handoff (`13-product-ingestion-and-photos.md` keeps the record) and its CEO, engineering and design reviews. A product has had one free-text `barcode`. This sub-phase gives it every code it is known by (barcodes, produce codes, a store's item numbers, the item code inside a weighed-item label), a kind that says how it is identified, and the vendor pages it is sold on. It is the foundation for product photos (1I), receipt matching by code (04, 2K) and assisted product creation (04, 2L–2N). Nothing here makes an outbound request.

**Build order.** The product sub-phases are built in this order, each landing on its own: 1H, then 1I, then 2L, then 2M, then 2K, then 2N just before the products helper. 2K moved after 2M on 2026-10-01: a count of the household's receipts found item codes on 3 of 166 lines (04, 2K).

**Identifiers.** `product_identifier` (`02`) holds one row per code:

- `gtin`: barcodes, stored as GTIN-14 with a valid check digit. UPC-A, EAN-13, EAN-8 and GTIN-14 normalize to the same value; UPC-E expands to UPC-A first. An 8-digit code that is valid both as EAN-8 and as UPC-E is read by the symbology the client reports; typed without one, the form asks "Is this EAN-8 or UPC-E?".
- `plu`, `vendor_sku`, `rw_item`: produce codes, a store's own item numbers, and the item code inside a weighed-item label. All three belong to one vendor; the same code may sit on each vendor's own product.
- `other`: a code that is none of the above, kept exactly as entered and matched exactly.

One pure module, `app/catalog/identifiers.py`, normalizes and validates codes and replaces the check-digit code in receipt resolution; `app/catalog/barcodes.py` parses weighed-item labels. Both are free of I/O and covered by table-driven and property-based tests.

**The barcode field stays.** The API keeps `barcode` and `clear_barcode` on product create, update and read, `barcode` on search hits, and `?barcode=` on the product list. They read and write the product's barcode identifier: its earliest `gtin` or `other` identifier, shown in display form (a GTIN-14 shortened to 8, 12 or 13 digits). PATCH replaces that identifier and leaves any others. The list parameter, search and the receipt rung normalize the query before matching, and a code another product holds still answers `409 barcode_taken`. An 8, 12, 13 or 14 digit code with a wrong check digit is refused with `422 invalid_gtin`; any other code is stored as `other`. The capture contract (04, 2F) does not change.

**Moving existing barcodes.** One reversible migration moves `product.barcode` into `product_identifier` and drops the column. Each moved row keeps the original string as `legacy_value` and `source = migrated_barcode`:

- valid GTIN forms become `gtin`;
- an 8-digit value valid both ways becomes `other` and is listed;
- a 4–5 digit value becomes a `plu` scoped to the product's exclusive vendor, or `other` when the product has none;
- anything else becomes `other`.

`kerp migrate --check-barcodes` prints the counts per outcome before the migration runs. The down migration restores the column byte for byte from `legacy_value`. The migration carries its own copy of the normalizer, so later changes to app code cannot change it.

**Kinds.** `product.kind` says how a product is identified:

| Kind | Shown as | For | Identified by |
|---|---|---|---|
| `branded` | Branded | A manufacturer's packaged product | GTIN |
| `private_label` | Store brand | A store's own brand | The store's item number, plus a GTIN when scanned |
| `random_weight` | Weighed | Meat, deli and cheese sold with a printed weight-and-price label | The label's item code at that store |
| `loose` | Loose | Produce sold by PLU or weight at the register, with no label | PLU at that store, or nothing |
| `unbranded_vendor` | Market stall | One stand's or market's own item | Its exclusive vendor |

The migration sets kinds from evidence: an exclusive vendor gives Market stall; a brand or a barcode gives Branded; anything else is Loose. The kind stays editable.

**New produce products (amendment, 2026-10-16, #371).** Produce is usually sold loose, by the pound or by the piece, and has no brand, but stores put one on it: their own name, a department header ("WET VEGETABLES - …") or a word like "Organic". So when a product is created or accepted for an ingredient whose category key is `produce` (and whose own words don't settle another category, `categories.is_produce`), whether from the product form, a receipt line made into a product, To identify's naming, or a clip or lookup accepted as new (`services/new_products.py`):

- A brand that is a vendor's name, a department header in capitals before a dash or colon, or a word that only describes the food (`is_never_brand`) is not kept, whoever gave it. On a clip or lookup of loose produce, only a brand the person typed on the review page is kept; a page's or a helper's brand is the store's word.
- **Packed produce keeps its brand (amendment, 2027-01-02, #694).** Packed means a fixed weight or volume, or more than one piece, in the pack, and not priced per weight, by the posted price or the page's own. Its brand from a page or helper is kept, unless it is a department header or a describing word. A vendor's name is kept only when the brand table lists it as a house brand (16, 2R), which makes the kind Store brand.
- Review says so before Accept: `POST /product-proposals/{id}/brand-check` answers for the ingredient, brand, pack and price chosen so far why the brand would be `dropped` (`not_a_brand`, `store_name`, `loose`, or null) and the kind the product then starts with. "Keep the brand" sends `keep_brand` with the accept, and the brand is saved as it is.
- The guided cleanup offers back a brand that was dropped from packed produce (kind `product_page_brand`), from the page it was accepted from, unless a person chose the brand there. A listed house brand is sure, any other a guess. Packed produce filed as loose is offered a kind, not the loss of its brand.
- With no brand and no barcode, and no kind chosen, the kind is Random weight when it was priced per weight (a receipt line in a mass unit, or a posted price per pound or kilogram), else Loose.
- The name drops a leading "Fresh" and a trailing count of one (", 1 ct", " (1 each)"): "Fresh Lantern peppers, 1 ct" is saved as "Lantern peppers". The guided cleanup's product-name check offers the same for existing produce (`short_name(..., produce=True)`).

- With no pack given, a name that says "bunch" ("Cilantro bunch", "Bunch of kale") makes the pack "1 bunch", unless the product was priced per weight; a clip or lookup gets the pack from its title's source. With a pack in bunches the name drops the word ("Cilantro"), since the pack says it; otherwise "bunch" stays in the name. The product form offers "Use 1 bunch" under the name for produce whose name says so, every pack unit choice offers `bunch`, and the short-name check drops "bunch" only when the pack is in bunches.
- The guided cleanup offers the pack "1 bunch" (kind `product_pack`) for produce whose name says "bunch" and whose pack is none or "1 each"; once accepted, the product-name check offers the name without the word.

How a loose product is sold: per weight (`random_weight`), per bunch (a pack of "1 bunch"), or per piece (a pack in `each`). Per-bunch prices compare per bunch until a bunch is weighed (04, "Showing a unit price" and 2E).

**Attributes.** `product.attributes` holds kind-specific details, validated by a Pydantic model chosen from the kind and the ingredient's category. Only meat and seafood had one in 1H:

- species;
- primal and cut, as free text;
- bone (bone-in or boneless);
- skin (skin-on or skinless);
- grade;
- form (whole, sliced, cubed or ground).

Produce has one too (added 2026-10-19):

- organic (true or false). Organic and conventional of one food are two products of one ingredient. A new produce product whose name or brand says "Organic" or "Organics" starts marked organic, even when that word is dropped as a brand. Offers and the comparison grid carry `organic` and take `organic_scope` (all, organic or conventional, default all).
- grade (small, medium, large, extra large or jumbo). A grade sets two products apart only when they are sold by the piece; sold by weight, a large and a small cost the same per pound.

A product moved to an ingredient keeps the attributes its new category has a place for and loses the rest. A value the new category refuses is dropped on its own; details that need a species the new category lacks leave `organic`. Other categories accept only `organic`.

**Commodities and varieties (amendment, 2026-10-27).** An ingredient is a commodity, and a product carries what tells its items apart. This is the shape the produce and food trade already use. PLU codes encode commodity, variety and size, with a 9 prefix for organic; GS1's product classification files by commodity and records organic as an attribute; USDA FoodData Central and USDA Foods name an item commodity-first, with the variety as a qualifier ("Apples, fuji, with skin, raw"). So:

1. A proper-noun cultivar (Fuji, Honeycrisp, Yukon Gold, Hass, Meyer, Walla Walla) is a produce product's `variety`, on a product of the commodity's ingredient ("apple", "potato"). A type that recipes call for by name and don't swap freely stays an ingredient of its own: red onion, cherry tomato, sweet potato, cremini, scallion. The standard list has no cultivar entries; a cultivar's name is a spelling of its commodity, and the matcher reads a commodity's cultivar words as not naming another food (`catalog/product_facts.VARIETIES`).
2. A meat ingredient is a species and cut (chicken thigh, ribeye steak, pork shoulder), after the institutional meat buying specifications and FoodData Central. Bone, skin, form, grade and lean ratio are attributes. Ground meat stays its own ingredient ("ground beef"), because it is its own item and recipe term.
3. A seafood ingredient is a market species (salmon, shrimp, tuna). The FDA Seafood List's finer market name ("Atlantic", "sockeye") is `species_detail`, beside `origin` (wild or farmed, never guessed from the species) and `count_size` (pieces per pound, "26/30" or "U15").
4. Organic is an attribute of any product. The name may say it; the attribute decides.
5. A recipe line for "apple" costs from every apple. Guidance about which cultivar suits it belongs in the line's note, or a pin to one product (07, 3C).

The attributes:

- meat: as above, plus `lean_pct` (50 to 99: 80 for "80/20") and `organic`; `grade` is stored in lower case ("choice", "prime");
- seafood: `species` (a market species, or other), `species_detail`, `origin`, `count_size`, `form` (whole, fillet, loin, steak, sliced, peeled, smoked or canned) and `organic`;
- produce: as above, plus `variety` (free text, up to 40 characters, as the store names it);
- every other category: `organic`.

A new product starts with the facts its words give (`product_facts.facts_for`): organic in the name or brand, a cultivar, and for meat and seafood the species, bone, skin, form, grade, lean ratio, origin and count size. Facts are read only when the words name the species, and a species the name says outright wins over one its cut implies ("pork sirloin" is pork); nothing is guessed from a brand ("Tarn Select" grades nothing: only "USDA Select" does). The person's own attributes win. Meat and seafood with no brand and no barcode, and no kind chosen, start as Weighed: they are sold by weight at a counter.

Two products that both set one of variety, lean ratio, species, market name, origin, count size, bone, skin, form, cut or a meat grade, to different values, are variants (04, 2P), whatever their names say.

**Whose value wins.** `product.field_source` records where each field came from, as `vendor.field_source` does (1F). When a person accepts a proposal (04, 2L), what they chose is written. Only an answer the lookup helper sends after a proposal was decided (04, 2N) uses 1F's rule, and then a person's edit always wins.

**Vendor facts for products.** These facts sit on `vendor`:

- `platform`: which storefront software its pages run on.
- `fetch_policy`: whether anything may fetch its pages.
  - `capture_only` is the default.
  - `server_fetch` lets the lookup helper fetch them. Only these vendors' listings get scheduled refreshes (04, 2N); the vendor page calls it "Check posted prices online".
  - `none` turns capture off for that vendor.
- `rw_layout`: where the item code and price sit in its weighed-item labels.
- `code_position`: where its receipts print item codes.

`vendor_location.platform_store_ref` maps a storefront's own store id to one of the household's locations. The interchange format becomes `kitchen-erp-vendors/2`, which carries these fields:

- Import reads `/1` and `/2`.
- Export writes `/1` when the new fields are empty and `/2` otherwise.
- The `kitchen-erp-vendors` repository's checks learn `/2` in the same change.

**Listings.** `vendor_listing` is a vendor's page for a product. It is keyed by vendor and canonical address: the page's canonical link, with the query string, fragment and any store-scope path removed. The removed scope is kept as `store_ref`.

### Acceptance criteria

87. GTIN normalization maps every UPC-A, UPC-E, EAN-8, EAN-13 and GTIN-14 form in its test table to the same GTIN-14 and refuses a wrong check digit. An 8-digit code valid both as EAN-8 and as UPC-E needs a symbology, and without one is never read silently. Invalid-check-digit vectors in tests carry an inline `pii-scan: allow`.
88. `parse_random_weight` reads the item code and price or weight from a table of labels under each supported layout and returns exact Decimals, or `None` for a zeroed price field.
89. A `vendor_sku`, `rw_item` or `plu` identifier without a vendor, or a `gtin` or `other` identifier with one, fails a check constraint. A duplicate scheme, value and vendor fails the unique index, which treats a missing vendor as equal (`NULLS NOT DISTINCT`).
90. The barcode migration has a seeded test. It upgrades from the previous head with synthetic barcodes of every form: GTIN forms, an ambiguous 8-digit value, 4–5 digit values with and without an exclusive vendor, and other text. It asserts each outcome, then downgrades and asserts the column is byte-equal to before. `kerp migrate --check-barcodes` prints the counts and changes nothing.
91. The existing barcode tests keep their assertions; only how fixtures set barcodes may change. These are the search, product, resolution, import, ingest and capture-contract tests, plus the 100 ms typeahead test (criterion 15). The OpenAPI document does not change for `barcode` fields or parameters.
92. A product's kind is set by the migration from the rules above, and each kind's attribute model refuses an unknown species and accepts `{}` for categories without a model.
93. `kitchen-erp-vendors/1` files import unchanged. A `/2` file round-trips its new fields, and an export with no new fields writes `/1`.
94. Canonical-address normalization strips query strings, fragments and known store-scope segments, and records the scope as `store_ref`. It is tested on invented storefront addresses.

## 1I — Product photos

Added 2026-10-01 with 1H. Every product gets a main photo: the household's own, a manufacturer's, or one from a vendor page, with a placeholder when there is none. The household's own photos look consistent because the product can be lifted off its background (a cutout) and shown on the card surface in either theme. Photos can be added to existing products here; photos that start a new product arrive with proposals (04, 2L).

**Storage.**

- **Originals** are kept under `MEDIA_PATH` (default `/data/media`) at `originals/<aa>/<bb>/<sha256>.<ext>`:
  - every original is stored with all metadata, including GPS, removed;
  - it is oriented upright and converted to sRGB;
  - it is capped at 3,000 px on the long edge, at quality 90;
  - nothing else in its pixels is changed (no colour adjustments).
- **Masks** are stored the same way under `masks/`. A mask is a single-channel PNG in the photo's displayed (post-EXIF) orientation, at the uploaded size. The server applies the same rotation and resize to the mask as to the photo.
- **Derivatives** are WebP at 160, 480 and 1,200 px, plus cutout renditions with alpha (`cutout-480`, `cutout-1200`, square, 8% padding). They live under `derived/`, keyed by the photo's sha, the pipeline version and, for cutouts, the mask's sha. They are disposable: `kerp images rebuild` recreates them byte for byte for a given pipeline version, and the pipeline version changes whenever Pillow or libwebp does.
- **Masks that cover too little or too much.** A mask covering under 5% or over 95% of the photo is discarded, and the photo has no cutout.

**Processing.** An upload is stored and queued without decoding. The api reads only the header, to refuse an unreadable type (`415 unsupported_image`), a photo over 50 megapixels (`422 image_too_large`) or a mask of the wrong size (`422 mask_mismatch`). The worker checks the size again before decoding. Receipts reuse the same guard in `ingest/raster.py`, with their own limit. A row starts with status `processing`, deduplicated on the uploaded bytes (`upload_sha256`), so the same photo twice returns the same image. The worker decodes, normalizes, hashes, makes derivatives and sets the photo `active`. A photo that fails to process says so on the product page, with Retry.

**Jobs.** Product work runs in `product_job`, with each stage's output recorded in `product_stage_result` (append-only, protected like `ingest_stage_result`). The worker claims receipts first, then product jobs, then name suggestions. It commits before any model call.

**Main photo.** `select_primary` is a pure function that runs on every insert, hide, use-as-main and unset. The person's choice wins. Otherwise the order is:

1. The household's photo with a cutout.
2. The household's photo without one.
3. A manufacturer's or Open Food Facts photo.
4. A vendor-page photo.

Within that order, higher resolution comes first, then the newest. A vendor-page photo matching photos on three or more other products of the same vendor is marked as a likely stock photo and ranks last (checked when a proposal is accepted, 2L). Choosing a main photo never deletes one. The worker and the person's choice both lock the product row before choosing.

**Serving.** `GET /api/v1/media/<sha>/<variant>-<pipeline_version>[-<mask_sha>]` requires a session or token and answers `Cache-Control: private, max-age=31536000, immutable`. Because the address names its version, a change produces a new address and nothing goes stale. A missing derivative whose original exists is rebuilt; a missing original is a `404`, and the product shows its placeholder.

**Backups.** `kerp backup` copies originals and masks (not derivatives) and records their hashes; `kerp restore` verifies each one and reports mismatches. Restore re-applies the runtime role's privileges from `app/core/grants.py` (`01`); the new append-only table is registered there.

**Cutouts.** A cutout comes from a mask. The Phase 6 app will send one; until then the optional products helper (04, 2N) sends one made by a background-removal model. The helper finds photos without a cutout through `cutout` lookup requests, queued automatically because the photo never leaves the machine (04, 2N). Its licence must allow this use (u2net is Apache-2.0, BiRefNet is MIT; isnet-general-use and BRIA RMBG-2.0 are refused), and the choice is recorded in `docs/licensing.md`. Without a mask, a photo simply has no cutout.

**Adding photos.** `POST /api/v1/product-photos` with `product_id` adds up to four photos to an existing product, each with a role:

- Product;
- Front label;
- Nutrition;
- Ingredients;
- Shelf tag.

The first is an `active` product photo; the label roles never become the main photo. The product page has "Use as main photo", "Hide" and "Show hidden (n)" (10).

### Acceptance criteria

95. Uploading the same photo twice to a product returns the same image. Stored originals, masks and derivatives contain no EXIF, XMP or GPS data, checked on a generated JPEG carrying GPS tags. A generated HEIC produces every derivative.
96. Deleting `derived/` and running `kerp images rebuild` reproduces byte-identical derivatives for the current pipeline version. A media address with a different pipeline version or mask sha is a different address.
97. A generated portrait photo with EXIF orientation 6 and a mask in displayed orientation produces a square cutout with alpha and 8% padding. A mask covering 2% of the photo produces no cutout, and the photo stays usable.
98. A photo whose header declares more than 50 megapixels is refused with `422 image_too_large` before decoding. An unreadable type is refused with `415`.
99. `select_primary` matches a table of photo sets covering the person's choice, stock-photo marks and the source order; choosing and then unsetting a main photo restores the rule's choice, and concurrent choices end with one main photo.
100. Media requires a session or token, answers `private, immutable` caching, and is served under `/api/v1` with no proxy change.
101. `kerp backup` and `kerp restore` include originals and masks, and restore reports any hash mismatch. Privileges after restore equal those after migrating, `product_stage_result` included.
102. With no mask, a photo is processed without a cutout. With a mask posted by a stub helper, it gets `cutout_source = tool`.
103. A cultivar's name ("Honeycrisp apple", "fuji") matches its commodity's standard entry, and the standard list has no cultivar entries; a type recipes name ("red potato", "sweet potato") keeps its own entry.
104. Whatever a new product's words say gives a valid attribute set for its ingredient's category: variety and organic for produce; species, bone, skin, form, grade and lean ratio for meat; species, market name, origin, count size and form for seafood; organic for any other food. The person's own attributes win.
105. A new meat or seafood product with no brand, no barcode and no kind chosen starts as Weighed.
106. Two products that set an item attribute (variety, lean ratio, a meat grade, origin, ...) to different values are variants; a product moved to another category keeps only the attributes that category takes.

## Out of scope for Phase 1

Barcode lookup against external product databases (the optional products helper does that outside this application; see 04, 2N), geocoding of typed addresses, drive times and routing, recipes, and anything involving purchases or prices. Address geocoding through a proxied public Nominatim is a small optional addition that may be made at the end of the phase if wanted, behind `ENABLE_NOMINATIM`, subject to the same no-outbound-by-default test as Overpass.
