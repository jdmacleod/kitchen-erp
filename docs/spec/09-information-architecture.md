# 09 — Information architecture

This document defines the app's navigation, routes, global context and cross-cutting surfaces. It replaces the table-oriented sidebar (Catalog, Purchases, Price book, Settings). Decision IDs in parentheses refer to the 2026-09-25 review record (see 08).

## Principle

Navigation follows the household's weekly loop, not the database schema:

```
Cook  →  Plan  →  Shop  →  Stock
  ↑                          │
  └──── stock gaps and recipes feed the next plan
```

Reference data (ingredients, products, vendors) is the foundation under the loop. It is reached from the workflows, from search, and from a quiet Catalog entry, rather than occupying the main nav.

## Sections

| Section | Phase | Sub-pages | Notes |
|---|---|---|---|
| Home | now | — | Unified inbox plus summaries; the first-run checklist until the first committed purchase (T11). |
| Cook | 3 (approved 2026-10-09) | Recipes | One sub-page: the recipes list carries the costing figures and filters, and the resolve page is reached from the inbox (07, 3E). Shown once migration 0042 is applied. |
| Plan | 4 (approved 2026-10-12) | Shopping list, Trips, Compare prices | Shown once migration 0050, the 4A migration, is applied (17; Phase 4 review, 2026-10-12). Compare prices moves here from Shop with 4A (D7, L4). |
| Shop | 2 (exists) | Purchases, Receipts, Shelf prices, Price changes, Compare prices | Compare lives here until 4A moves it to Plan (D7, L4); `/shop/compare` then redirects. Price changes is 2Y-1 (`20`, R1). |
| Stock | 5 | Pantry, Par levels | Dormant until Phase 5 is approved. |
| Catalog | 1 (exists) | Ingredients, Products, Vendors | Footer entry. The ingredient detail page is the hub. Vendors has a list/map toggle (T9). |
| Settings | exists | Kitchens, Users, API tokens, Capture, System | System holds health detail and "log out everywhere" (T10). |

**Phase gating.** The sidebar shows only sections whose phase is built. Today those are Home, Shop and Catalog, plus Settings; Cook joins them, before Shop, once the Phase 3 migration is applied (Phase 3 review, 2026-10-09), and Plan joins between Cook and Shop once the 4A migration is applied (Phase 4 review, 2026-10-12), so the order is Home, Cook, Plan, Shop.

- **Source:** the authenticated `GET /api/v1/health` response carries a `features` list derived from the migration head (S4). It carries that list even when the response status is 503. The list is `catalog` (0003), `shop` (0005), `cook` (0042, the migration that creates the recipe tables) and `plan` (0050, the 4A migration that creates the shopping-list tables; 17).
- **While loading (D11):** the navigation renders the Phase 1–2 sections at once, and also while `/health` is pending or failing. `features` can only add sections, never remove them. A section added later takes its fixed place in the order above.
- **No placeholders:** empty sections are never shown.

**Build line.** The build line and status dot stay in the sidebar footer (T10; issue #12).

**A newer build (#209).** A tab remembers the `commit` that `/health` reported when it first answered. When a later poll (every 60 s, and on refocus) reports a different one, the stack was redeployed under it, and a neutral inline notice above the page's own Notice says "A new version is ready." with Reload (the one action, so the only blue) and "Not now". It never reloads on its own, since a form may hold typed input. It survives navigation, "Not now" hides it until the commit changes again, and nothing shows while either commit is missing or "unknown" (a dev build or an older API).

## Routes

Keep the old paths as client-side redirects for at least one release, preserving route parameters.

| New route | Replaces |
|---|---|
| `/` | `/` |
| `/review` | new in UI-11, `22`: this week's questions (reached from Home's questions row; no nav item) |
| `/shop/purchases`, `/shop/purchases/new`, `/shop/purchases/:id` | `/purchases`, `/purchases/new`, `/purchases/:id` |
| `/shop/receipts` | `/receipts` |
| `/shop/receipts/identify` | `/to-identify` (reached from the inbox; no nav item, T6) |
| `/shop/receipts/recheck` | new for issue 382 (reached from the inbox; no nav item) |
| `/shop/offers/match` | new for 2U, `18` (reached from the inbox; no nav item) |
| `/shop/shelf-prices` | `/prices/new` |
| `/shop/price-changes` | new for 2Y-1, `20` |
| `/shop/compare` | `/compare` (D7); itself a redirect to `/plan/compare` once 4A is built |
| `/catalog/ingredients`, `/catalog/ingredients/:id` | `/ingredients`, `/ingredients/:id` |
| `/catalog/ingredients/link` | new in 1G (reached from the inbox and the Ingredients list; no nav item) |
| `/catalog/products`, `/catalog/products/:id` | `/products`, `/products/:id` |
| `/catalog/products/review/:id` | new in 2L (reached from the inbox; no nav item, PD1) |
| `/catalog/products/photograph` | new in 2L: Capture's "Photograph a product" (PD12; no nav item) |
| `/catalog/products/posted-prices` | new in 2N: the "posted prices changed" inbox row's Review (no nav item) |
| `/catalog/vendors`, `/catalog/vendors/:id` | `/vendors`, `/vendors/:id` |
| `/catalog/vendors?view=map` | `/map` (T9) |
| `/catalog/bridges` | `/price-book/needs-bridge` (reached from the inbox; no nav item) |
| `/settings/kitchens`, `/settings/users`, `/settings/tokens`, `/settings/system` | `/settings/home-bases`, `/settings/users`, `/settings/tokens` |
| `/settings/capture` | new in 2M: the bookmarklet (PD19) |
| `/capture/clip` | new in 2M: the clip window the bookmarklet opens; no chrome |
| `/cook/recipes`, `/cook/recipes/:id` | new in Phase 3 (07, 3E; Phase 3 review, 2026-10-09): the recipes list and the recipe page |
| `/cook/recipes/resolve` | new in Phase 3: the recipe-names inbox row's Resolve (no nav item) |
| `/cook/recipes/posted-prices` | Prices worth recording (#612), from the line on the recipes list (no nav item, and no inbox row: these recipes already have a usable cost) |
| `/cook/costing` | redirects to `/cook/recipes?completeness=incomplete`, the list filtered to recipes whose cost is not yet complete; it was reserved as a page and became a filter |
| `/plan/list` | new in 4A (17; Phase 4 review, 2026-10-12): the kitchen's open list; `?list_id=` opens an archived one |
| `/plan/trips`, `/plan/trips/:id` | new in 4B: the trips list and the trip page with its three variants |
| `/plan/trips/:id/stop/:seq` | new in 4C: the at-the-store screen for one stop of the chosen variant (no nav item) |
| `/plan/compare` | `/shop/compare` and `/compare` (D7, L4; both redirect with their parameters, built with 4A) |

Dormant routes, built with their phase: `/stock/pantry`, `/stock/par` (Phase 5).

The vendor map is the Vendors page's map view (T9). It keeps every current map function, including dropping a pin to create a vendor and its location in one act. That is the only way to create a location, and it is the first step of the first-run path (issue #15). The Phase 4 trip planner reuses the same map component.

## Global chrome (desktop, 1024px and wider)

The sidebar, top to bottom:

1. The wordmark "Kitchen ERP" in Fraunces.
2. **Search** (⌘K / Ctrl+K) and **Capture** side by side.
3. Sections. Only the active section expands to show its sub-pages. Home shows the inbox count badge.
4. Footer: Catalog, Settings, the current kitchen (the switcher, shown only with two or more kitchens; built with 4A, Phase 4 review, 2026-10-12, L7), the signed-in user, and the build line with its status dot.

"New purchase" is not a nav item; it lives under Capture and as the primary action on Shop pages.

**Inbox badge (G6, G16):**

- It counts inbox rows, and an aggregate row counts once.
- It stays hidden until the first inbox response arrives.
- On an inbox error it shows a neutral "!" labelled "Couldn't check what needs you" (D6).

## Kitchen scoping (Phase 4, approved 2026-10-12)

The kitchen switcher and the per-user current-kitchen preference were deferred on 2026-09-25 (S3) and return with sub-phase 4A (17; Phase 4 review, 2026-10-12, L3 and L7). The current kitchen is a per-user server setting (`GET`/`PUT /api/v1/me/settings`), so it follows a person across devices; the client sends it on scoped calls and never relies on the server to remember it. The switcher is a neutral chip in the sidebar footer, above the signed-in user, and the top row of the More sheet on phones; it is shown only with two or more kitchens, and the palette offers "Switch to <kitchen>" for each other kitchen. The List tab's header names the kitchen.

What is scoped (L3):

- Shopping lists and trip plans belong to a kitchen and take an explicit `home_base_id`. Each kitchen-scoped panel carries the kitchen's name as a neutral tag.
- Compare prices and the recipe cost table get an optional kitchen filter, off by default, which restricts prices to that kitchen's vendor locations. The per-kitchen cost view is computed on demand and never snapshotted; `recipe_cost_snapshot` stays household-wide (`07`, 3D).
- Find nearby keeps its own kitchen picker, pre-set to the current kitchen; choosing the nearest kitchen when creating a location is unchanged; Capture's no-geolocation fallback keeps the remembered location.

Everything else stays household-wide. Two rules stand:

- Scoped endpoints take an explicit `home_base_id`; the server never infers scope from a hidden session value. `GET /plan/list` without one is a 422.
- Switching kitchens never hides price data recorded at the other kitchen's vendors: purchases, observations, offers and costing are household-wide, and switching changes no figure on a page without the filter.

Recipe costing is household-wide: every qualifying price counts, whichever kitchen's vendors recorded it (Phase 3 review, 2026-10-09, settling T8); the Phase 4 filter is the one exception, and it is explicit.

## Search

A command palette opened by the Search button or ⌘K, and the Search tab on phones.

- It searches ingredients, products (including exact barcode), vendors and, once Cook is built, recipes through one endpoint, `GET /api/v1/search?q=`. `q` is 1–200 characters, and the endpoint returns typed results with a display label and route. It reuses the existing trigram ranking.
- Results are grouped by type, ingredients first, keyboard-navigable, and open the item's page. A group with no hits is hidden. Recipes are a group of their own, after Vendors, matched on title and path, each row showing the title with its dirty or parse-error badge (Phase 3 review, 2026-10-09).
- Before typing, it shows the last five opened results remembered on this device in localStorage (G15), or the hint "Type a product, ingredient, vendor or barcode." Storage failures degrade quietly to the hint.
- Actions and pages are searchable too (UI-2.9): things to do ("New purchase", "Log a shelf price", "Add product") and pages to go to ("Compare prices", "Needs a bridge", Settings pages), matched in the app by name and synonyms and shown as an Actions group after the search groups. Only actions whose section is built appear, from the same `features` list the navigation uses, and admin pages appear only to admins. An "Add …" action opens its page with `?new=1`, which opens the create drawer and is then removed from the address. Actions are never remembered as recents. Before typing, four common actions follow the recents or the hint. With Cook built, the pages "Recipes" and "Resolve recipe names" and the action "Rescan recipes" join the Actions group. With Plan built (`plan` in `features`; Phase 4 review, 2026-10-12), "Switch to <kitchen>" for each other kitchen, the pages "Shopping list" and "Trips", the action "Plan a trip" join it, and "Compare prices" opens `/plan/compare`.

## Capture

One entry point for getting data in, with four modes:

| Mode | For | Leads to |
|---|---|---|
| Log a shelf price | Spotting a price without buying | Price entry by barcode or product name (G3) |
| Scan a receipt | Store purchases | Photo upload, then the confirmation notice "Receipt uploaded. It'll appear in Needs you once it's read." (G1) |
| Enter a purchase | Markets and stands without receipts | Manual purchase entry |
| Photograph a product | A product not in the catalog yet (2L, PD12) | Camera, up to four photos with roles, then the notice "Photo saved. It'll appear in Needs you once it's identified." |

- **Where it opens:** a bottom sheet on phone and tablet; a small centred dialog with the same four options on desktop (G14).
- **Store detection:**
  - With geolocation, Capture pre-fills the nearest adopted vendor location ("Near {vendor}") with one tap to change, and shows "Finding where you are…" with Skip while it waits.
  - Without geolocation, it pre-fills the last-used location and says so, "Last used: {vendor} · change", in a squash outline. It never says "Near" (G2).
- **Camera:** barcode scanning with the camera is deferred to Phase 6 (S1). Typed barcodes and wedge scanners work.

## Unified inbox

Every queue of work the system could not finish on its own feeds one list on Home, with one count shown on the Home nav item and the phone Home tab.

**What counts (22, UI-11; amended 2027-01-02).** Receipt, Careful look, Couldn't read and Backups rows show and count at once. The rest of the count is how many of this week's questions are left, shown as one row that opens `/review`. Every other kind below keeps its row and its page, folded under "Can wait" on Home and left out of the count, so the count after a long absence is at most ten questions plus what shows at once.

| Kind | Source | Title (example) | Fix action |
|---|---|---|---|
| Receipt | Draft or reviewed purchase awaiting a location or commit; named by its store once one is set, so two from one day differ | "Finish the Tideline Market receipt from Sep 24" ("Finish the Sep 24 receipt" before a store is chosen) | Choose location / Review |
| Careful look | A receipt draft held because its lines are far off its printed total (04, #121), in place of its Receipt row | "The Tideline Market receipt from Sep 24 needs a careful look" (the day alone before a store is chosen), detail "Its lines add up to 41.20, but the receipt says 12.85. The flagged lines are shown first." | Review |
| Couldn't read | Failed ingest job (D4); drafts belonging to a failed job are not listed twice | "A receipt couldn't be read" | Open receipt (Retry and Enter by hand sit together on that page, G5) |
| Identify | Unmatched lines on committed purchases, as one aggregate row (T6); ignored and kitchen supply lines (04, 2T) are not unmatched | "23 receipt lines to identify" | Review lines → `/shop/receipts/identify` |
| Bridge | Products whose current observations failed to normalize (no density, unknown measure, no pack) and that are worth doing: in a recipe, or bought on two days in the last year (04, #592), one aggregate row (T7, #186), gone when none is left; a product failing two ways counts once. The detail names the reason, or breaks the count down by reason when they differ | "71 products need a pack size before their prices compare" | Set packs / Add densities / Add measures / Review → `/catalog/bridges` |
| Vendor suggestions | Pending `vendor_suggestion` rows, one aggregate row (03, 1F) | "7 vendor suggestions to review" | Review → `/catalog/vendors?suggestions=1` |
| Link | Ingredients still To review against the standard list, one aggregate row (03, 1G) | "13 ingredients to link to the standard list" | Review → `/catalog/ingredients/link` |
| Ingredient duplicates | Pairs of ingredients that look like one food entered twice, one aggregate row (03, #346) | "3 possible duplicate ingredients" | Review → `/catalog/ingredients/link#duplicates` |
| Tidy the catalog | Fixes the catalog's checks propose for what it already holds: categories, ingredient names, USDA links, product names, brands and kinds (#349). Merges have their own row and are not counted here | "Tidy the catalog: 12 suggestions" | Review → `/catalog/cleanup` |
| USDA | Linked ingredients with unreviewed USDA densities or measures, one aggregate row, only when USDA data is loaded (03, 1G) | "9 ingredients have USDA densities to review" | Review → `/catalog/bridges#usda` |
| Bridge | Densities, measures and product densities saved as unconfirmed, one aggregate row (issue 356) | "12 bridge values wait for a check" | Check → `/catalog/bridges#unconfirmed` |
| New product | Pending new-product proposals, one aggregate row (2L, PD3) | "5 products to review" | Review → the oldest proposal |
| Product update | Pending product-update proposals, one aggregate row (2N) | "2 product updates to review" | Review → the oldest |
| Re-read | Re-read proposals ready with changes, one aggregate row (04, 2S) | "3 re-read receipts to review" | Review → the oldest |
| Older rules | Drafts read with older line rules that Re-check works on, one aggregate row (04, 2S; issue 382). Committed purchases are left out, and a draft stops counting once re-checked under today's rules | "3 drafts were read with older rules" | Re-check them → `/shop/receipts/recheck` |
| Posted prices | Refreshed listing prices awaiting a decision, one aggregate row (2N) | "4 posted prices changed" | Review |
| Flyer offers | Relevant circular offers waiting to be matched to a product, one aggregate row (18, 2U) | "12 flyer offers to match" | Match → `/shop/offers/match` |
| Flyer source | A circular a person can do something about: its current week failed or isn't allowed after its last attempt, or nothing was published for three weeks. A week not published yet makes no row (#592). One row per source (18, 2U) | "Larkspur Market's circular couldn't be read this week" | Open → its vendor location |
| Recipe | Distinct normalized recipe names that resolve to no ingredient and are not ignored, one aggregate row like Identify (07, 3C; Phase 3 review, 2026-10-09). The detail names how many recipes they touch | "14 recipe names to resolve" | Resolve → `/cook/recipes/resolve` |
| Backups | The nightly backup check is amber for any reason but "not set up" (follow-ups plan 2026-12, Part 1). One row; the detail gives the reason and what to do for the way the last run failed, and it clears when a backup succeeds | "Backups need you" | Open system → `/settings/system` |

API (T5): `GET /api/v1/inbox`.

- **Rows:** items with `kind`, `title`, `detail`, `action_label`, `action_route` and `created_at`. Receipts come first (`receipt`, `receipt_held`, `receipt_failed`, `identify`, `reread`, `older_rules`), then `backups`, then products and prices, then the catalog's backlog (`bridge`, `unconfirmed_bridges`, `usda`, `link`, `ingredient_duplicates`, `catalog_cleanup`, `recipe`), oldest first within each group, so the backlog never pushes a receipt off a phone's first screen (amended 2026-11-12). Each kind is computed from existing tables; no inbox table is required.
- **Questions:** the response carries `questions: {left, more}`, this week's questions still to answer and how many more "Ten more" could add. The first inbox read in a week chooses that week's questions.
- **Reading line:** the response also carries `reading: {count, oldest_at}` for receipts being read (pending or running ingest jobs, and pending or running re-reads, 2S), and the same for product pages and photos (2L). Home shows one line, "Reading 2 receipts and 1 product page…", above the list, and it is not counted in the badge (G1, PD7). While a batch of several is being read, `reading` also carries `batch_done`, `batch_of` and `minutes_left`, and the line reads "Reading 4 of 12 receipts · about 8 minutes left"; with no finished read to go by, it ends "…" with no estimate (issue 122).
- **Receipt rows** carry `trust` and `gap`, so the row shows "Adds up" or "Check the lines · off by $0.30" beside its title (issue 122). Lookups waiting on the products helper get their own line only when overdue: "3 barcodes waiting for the lookup helper since 2 pm · Check System" (PD7).
- **Stalled reading:** when `oldest_at` is older than `INGEST_STALL_MINUTES` (default 10), the line turns squash: "Reading is taking longer than usual · Check System" (D21).
- **Errors:** any kind's query failing fails the whole request, and Home shows an error, never "Nothing needs you" (D6).
- **Freshness:** mutations that resolve an item invalidate the inbox, so it leaves without a manual refresh.

The separate "Needs a bridge" and "To identify" nav items are removed; their pages remain, reached from inbox actions.

Kitchen supplies (04, 2T, #262) add no section, route or inbox kind. A receipt line is marked a supply in review or on To identify, beside Ignore; the spend shows on the purchase page and in a location card's "Prices here" (10). Supplies stay inside Shop until a phase gives them products of their own.

Phase 4 adds no inbox kind (17; Phase 4 review, 2026-10-12): a list, a claim, a plan or a stop is work a person chose, not something the system could not finish, so nothing in Plan feeds Needs you.

## Phone and tablet

Below the `lg` breakpoint (1024px), the sidebar is replaced by a bottom tab bar (G19):

| Tab | Contains |
|---|---|
| Home | Wordmark, inbox, recent purchases (G13) |
| Purchases → List | Shop → Purchases until `plan` is a feature; then "List", Plan → Shopping list, with the kitchen's name in its header (T18; Phase 4 review, 2026-10-12, L6 and L7), and Purchases moves under More. |
| Capture (centre, raised) | The capture sheet |
| Search | The search palette as a full screen |
| More | The kitchen switcher at the top of the sheet, with two or more kitchens (L7); then Cook (once built), Plan's other pages (Trips, Compare prices) and Purchases once Plan is built, Shop's other pages, Catalog, Settings; Stock once built |

Sit-down tasks (recipes, pantry management, catalog editing) live under More. In-store tasks are one thumb away. Only the shell (app shell, navigation, tab bar) changes at `lg`; page layouts keep their own breakpoints.
