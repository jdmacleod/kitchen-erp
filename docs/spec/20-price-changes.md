# 20 — Price changes since last time (2Y)

**Status: draft, 2026-12-29; not approved.** Nothing here is built until the
rulings at the end are settled and this line says approved. Tracked in #582.

The price book shows one product at a time. This sub-phase adds one page that
looks across all of them: of the things we bought again, which cost more than
last time, which cost less, and what did that add up to? The Consumer Price Index
(CPI) sits beside the answer as context.

Slices: **2Y-1** the comparison and its page, **2Y-2** the CPI, **2Y-3** the
trend by quarter. Each is useful without the next.

## Why it counts instead of estimating

A household inflation rate was proposed in #579 and closed after a trial. A rate
treats a household's purchases as a sample and infers something wider from them,
and one household buys too few repeat items for that.

This page describes only the purchases themselves. Comparing a price with the
last price paid for the same product is arithmetic, so it carries no margin of
error. The claim is smaller, and the page must keep it small:

- It never says "inflation", "rate" or "index" about the household's own figures.
- It gives no verdict against the CPI: no "you beat inflation", no score, no
  colour for good or bad.
- It gives no dollar total for less than 12 months, because one item can swing a
  short period.
- It always says how many purchases it rests on, and what it left out.

## Definitions

**Purchase of a product.** All the lines for one product on one committed
purchase, taken together: total price paid over total quantity. Two lines for the
same yogurt on one receipt are one purchase of it.

**Repeat purchase.** A purchase of a product together with the previous purchase
of the same product, in order of `purchased_at`. The later one is *now* and the
earlier one is *last time*. Buying a product five times gives four repeat
purchases. Merged products count as the product they were merged into.

**The period.** The 12 months ending today, in `HOUSEHOLD_TIMEZONE`. A repeat
purchase belongs to the period its *now* date falls in. *Last time* may be
earlier, by up to 24 months; an older one is too old to compare.

**What is left out before pairing:**

- prices with no purchase behind them (shelf, flyer and web prices);
- voided prices, and items that cost nothing;
- kitchen supplies and ignored lines, which have no product;
- alcohol, which the CPI's "food at home" also leaves out (see "Alcohol").

**Prices** are what was paid: sales included, before tax and deposits, as
`price_observation` records them.

## Comparing two purchases

Two purchases are compared only when their quantities are in the same unit, or in
units that convert exactly, such as ounces and pounds. A comparison that would
need a density, a named measure or a pack size is **not made**. In a local trial,
comparisons across such a bridge were mostly artifacts of the bridge: an
approximate weight for one pepper becomes a false price change when the next
peppers are bought by the pound. The page counts these as "couldn't be compared".

For the rest, with both unit prices in the *now* unit:

| Figure | Calculation |
|---|---|
| `cost_last_time` | quantity bought now × unit price last time |
| `effect` | price paid now − `cost_last_time` |
| `ratio` | unit price now ÷ unit price last time |

Each repeat purchase then falls into exactly one group:

| Group | Rule |
|---|---|
| Check | `ratio` above 2 or below 0.5 |
| About the same | `ratio` from 0.98 to 1.02, both included |
| Cost more | any other `ratio` above 1 |
| Cost less | any other `ratio` below 1 |

"Check" purchases are left out of every total. They are often a wrong unit or
quantity, and even when real, one of them can move the total by several points.

Over the purchases that are counted (more, same and less):

- **Total effect** = the sum of `effect`.
- **Percent** = total effect ÷ the sum of `cost_last_time`.

All arithmetic is Decimal and unrounded until the response is built. The limits
above are constants in one module, not settings.

### A worked example

Invented products and prices. The CPI columns are used in 2Y-2.

| Product | Last time | Now | `cost_last_time` | `effect` | CPI then | CPI now |
|---|---|---|---|---|---|---|
| Rolled oats | $4.00 each | 1 at $4.40 | $4.00 | +$0.40 | 300 | 306 |
| Peaches | $1.50 per lb | 3 lb for $3.75 | $4.50 | −$0.75 | 303 | 306 |
| Sandwich bread | $3.50 each | 1 at $3.50 | $3.50 | $0.00 | 306 | 306 |

One cost more, one about the same, one cost less. Total effect −$0.35 on $12.00,
or −2.9%. At the CPI's pace it would have been +$0.12.

## 2Y-1 — The comparison and its page

### Where the work is done

The arithmetic lives in `backend/app/catalog/price_changes.py`: pure, no database
access, tested with Hypothesis. `backend/app/services/price_changes.py` reads the
purchases and calls it. Results are worked out on each request and never stored,
so a correction in review shows at once. There is no migration.

### Alcohol

Nothing in the catalog marks alcohol today; it shares the "beverages" category
with juice and coffee. `backend/app/catalog/alcohol.py` decides from the
ingredient: a reviewed list of standard-list keys, then whole words in the names
of ingredients the household added itself. "Red wine" is alcohol; "red wine
vinegar", "ginger beer" and "vanilla extract" are not. The page says how many
purchases were left out for this reason, so a wrong call can be seen.

### API

`GET /api/v1/price-changes` returns the summary:

- `period`: `from` and `to`;
- `counts`: `more`, `same`, `less`, `check`, `not_compared`, `too_old`, `alcohol`;
- `total`: `effect`, `cost_last_time` and `percent`, or null with fewer than 30
  counted purchases;
- `by_store`: the counts and effect for `same_store` and `other_store`;
- `coverage`: what the counted purchases cost, as a share of everything spent on
  item lines in the period, unidentified lines included and supplies, ignored
  lines and known alcohol left out;
- `movers`: the 10 counted repeat purchases with the largest `effect`, up or down.

`GET /api/v1/price-changes/items?group=&store=&cursor=` lists the repeat purchases
behind any of those numbers, newest first. `group` is `more`, `same`, `less`,
`check` or `not_compared`; `store` is `same` or `other`.

Each item has the product and ingredient; the date, store, quantity, unit price
and purchase id of both purchases; `effect`, `ratio` and `group`; `same_store`;
and `sale_then` and `sale_now`. A price is a sale under the existing rule:
`is_promo`, or a regular price above it (issue 381).

Money and ratios are decimal strings. Unit prices are shown in the household's
display units through `unit_display`; the calculation doesn't use them.

### The page

**Shop › Price changes**, at `/shop/price-changes`, after Shelf prices. On a phone
it is reached from More. It looks back at what was bought, which is Shop's
subject; Compare prices, in Plan, is for deciding where to go next (R1).

- **Header:** "Price changes", with the line "What you bought again in the last 12
  months, compared with the time before." There is no primary action.
- **Summary:** "120 bought again: 38 cost more, 57 about the same, 25 cost less."
  Each count filters the list below. Then "You paid $21 more than at last time's
  prices (+1.9%)."
- **Store line,** when any purchase was at another store: "$18 of that at the same
  store, $3 from buying somewhere else." A cheaper store is a real saving, but it
  isn't a price that fell, so the two are never blended silently (R2).
- **What moved most:** the movers, by dollars. Each row has the product, both
  dates, both unit prices, the effect, and "on sale" beside a sale price, because
  a sale ending is not a price rise. The row opens the product's price history.
- **Prices to check:** hidden when empty. "3 prices more than doubled or halved.
  They're left out of the totals until you've checked them." Each row links to
  both purchases, where a wrong quantity or unit can be corrected.
- **Everything else:** the full list, with the group and store filters.
- **Footnote:** the coverage and what was left out: "Covers 62% of grocery
  spending in this period. Left out: 4 that couldn't be compared, 11 last bought
  over two years ago, 2 alcohol."

**Thin data.** With 1 to 29 counted purchases, the page shows the counts and the
list, and in place of the total: "Totals appear after 30 repeat purchases. You
have 12." With none: "Nothing bought twice yet." A failed request is an error,
never an empty state.

**Colour.** More and less are both neutral, with a sign and a word. Squash marks
Prices to check; olive marks a sale price; blue is only for links and controls.

### Acceptance criteria

- **Y1.** The worked example gives the counts, effects, total and percent shown.
- **Y2.** Two lines for one product on one purchase make one purchase of it, at total price over total quantity.
- **Y3.** Five purchases of a product in the period give four repeat purchases, each paired with the one just before it, whatever order they were entered in.
- **Y4.** Ounces against pounds are compared exactly. A comparison that needs a density, named measure or pack size is counted in `not_compared` and in no total.
- **Y5.** Ratios of exactly 0.98 and 1.02 are "about the same"; exactly 0.5 and 2 are counted; anything beyond is "check" and in no total.
- **Y6.** Shelf, flyer and web prices, voided prices, free items, supplies and drafts never appear, on either side of a comparison.
- **Y7.** A pair 24 months apart is compared and one a day older is counted in `too_old`; dates are taken in `HOUSEHOLD_TIMEZONE`.
- **Y8.** A product merged into another is compared as one product.
- **Y9.** Alcohol is left out and counted, with a test for each example under "Alcohol".
- **Y10.** Every counted repeat purchase is in exactly one of `more`, `same` and `less`; the listed effects sum to the total; and `same_store` plus `other_store` equals it (property-tested).
- **Y11.** With 29 counted purchases `total` is null; with 30 it isn't.
- **Y12.** Correcting a purchase changes the page on the next request.
- **Y13.** No float anywhere on the path, and money and ratios are strings in the API.
- **Y14.** The summary answers within 500 ms with 10,000 purchase lines.
- **UI-10.1.** The page shows its summary, movers, check list, list and footnote on desktop and phone, and its thin, empty, loading and error states.
- **UI-10.2.** The words "inflation", "rate" and "index" describe only BLS figures, and no rise or fall is coloured.

## 2Y-2 — The CPI as context

### What it adds

Two lines under the summary:

> If each item had followed the CPI since you last bought it, you'd have paid $26
> more in the Los Angeles area, or $19 more at the US average.
>
> Food at home, November 2026: up 4.5% in a year in the Los Angeles area, 3.1% in
> the US.

The first is the **yardstick**. For each counted repeat purchase it takes
`cost_last_time` × (CPI in the *now* month ÷ CPI in the *last time* month − 1),
and sums them. Items were last bought at different times, so a single yearly
percentage would not be a fair comparison; this follows each item's own dates.
The second is the published figure, for reference.

A note on the page gives the known differences: the CPI includes sales tax and
ours doesn't; the CPI covers an average household's purchases at many stores, and
ours covers what this household bought at least twice; and local figures are less
steady than national ones.

### Which series

All are "food at home", not seasonally adjusted, from the US Bureau of Labor
Statistics (BLS): `CUUR` + area code + `SAF11`.

- **National** (`0000`) is always fetched when the CPI is on.
- **Local** comes from `CPI_AREA`, an area code with no default. Without one, only
  the national figures show.
- `backend/app/catalog/cpi_areas.py` lists the codes that can be used, with the
  name the page shows: the four census regions, and the metropolitan areas with a
  food-at-home series. A code not on the list stops the application at start, with
  the valid ones in the message. Each code is checked against the API before it is
  added. A household with no listed metropolitan area uses its region.

| Code | Name shown |
|---|---|
| `0100`, `0200`, `0300`, `0400` | the Northeast, Midwest, South, West |
| `S12A` | the New York area |
| `S23A` | the Chicago area |
| `S49A` | the Los Angeles area |

The table shows examples; the module holds the full list.

### Fetching

`ENABLE_CPI=false` in `.env.example`, beside the other optional integrations. When
it is on:

- The idle worker makes at most one request a day, and only while the newest
  stored month is older than last month. `kerp cpi fetch` does the same at once.
- One request to the BLS public API, version 1, which needs no key, asks for both
  series over the current and three previous calendar years. That covers a
  12-month period and a 24-month look back.
- It sends series codes and years. That tells BLS the area the household chose,
  and nothing else about it. The page and `.env.example` say so.
- HTTPS only, to the one fixed host, with no redirects, a 30-second limit and a
  1 MB limit. The reply is untrusted: it is checked against a Pydantic model,
  values are parsed from strings to Decimal, and an unexpected series, period or
  value rejects the whole reply.
- Failures are logged and tried again the next day. They never affect the rest of
  the page.

### Storage

```
cpi_value(
  series_id TEXT, month DATE,          -- first of the month; PK (series_id, month)
  value NUMERIC(10,3) NOT NULL CHECK (value > 0),
  retrieved_at TIMESTAMPTZ NOT NULL
)
```

A successful fetch replaces all of a series in one transaction. BLS sometimes
moves a series to a new base period, and a mix of old and new values would be
silently wrong. A month BLS did not publish has no row. The migration is
reversible, and the table is an ordinary one that can be fetched again.

### Missing months

BLS never published October 2025, and the newest month is always some weeks
behind. For the yardstick, a month with no value uses the latest published month
before it, up to three months back. If any counted purchase still has no value,
that area's yardstick is hidden and the page says the CPI figures are out of date
or don't go back far enough. A partial yardstick would cover different purchases
from the total beside it.

The published 12-month figure never does this. Without both months it reads "BLS
published no figure for October 2025, so there's no 12-month change for October
2026."

### What BLS asks for

The page shows "Source: US Bureau of Labor Statistics, retrieved 11 December
2026", and the statement its API terms require: "BLS.gov cannot vouch for the data
or analyses derived from these data after the data have been retrieved from
BLS.gov." It doesn't use the BLS logo.

### Acceptance criteria

- **Y15.** With `ENABLE_CPI` off, no request is made, no CPI line shows, and the rest of the page is unchanged.
- **Y16.** The worked example's yardstick is $0.12.
- **Y17.** The request holds only series codes and years, and at most one is made a day, also after a failure or a restart.
- **Y18.** A reply with an unknown series, a non-numeric value other than BLS's "-" for a missing month, or a redirect changes nothing stored.
- **Y19.** A fetch replaces a series completely: after a reply on a new base, no old value remains.
- **Y20.** A purchase in a missing month uses the month before; more than three months back hides that area's yardstick, with the reason.
- **Y21.** The published 12-month change is never worked out from a substitute month.
- **Y22.** An unknown `CPI_AREA` stops the application at start and names the valid codes.
- **Y23.** The migration upgrades and downgrades cleanly.
- **UI-10.3.** The source, retrieval date and BLS statement show whenever a CPI figure does. The national and local figures are labelled in words, not by colour.

## 2Y-3 — Trend by quarter

A chart of the last eight calendar quarters. Each is one bar split into the share
that cost more, stayed about the same and cost less, with the number of purchases
under it. A repeat purchase belongs to the quarter of its *now* date.

- It shows shares and counts, never dollars or percentages of price: a quarter is
  too short for those.
- A quarter with fewer than 10 counted purchases shows its count and no bar. The
  current one is labelled "so far".
- The parts are told apart by position and label as well as shade, and the same
  numbers are in a table for screen readers.
- `GET /api/v1/price-changes/trend` returns the counts per quarter.

### Acceptance criteria

- **Y24.** The quarters' counts equal those of the items in them, and a purchase late on the last evening of a quarter falls in that quarter in `HOUSEHOLD_TIMEZONE`.
- **Y25.** A quarter with 9 counted purchases has no bar, and one with 10 does.
- **UI-10.4.** The chart is readable at 390px and in both themes, and its table has the same numbers.

## Out of scope

- A household inflation rate or index (#579).
- Smaller packs. A shrunk pack is usually a new product, so it is never paired
  with the old one. Linking the two needs its own design (R4).
- Comparing one brand or quality with another.
- The six BLS grocery groups, and any split by category.
- Alerts, inbox rows, and a card on Home.
- Sharing figures between households.

## Rulings to make

Each has a recommendation, which the text above already follows.

| | Question | Recommendation |
|---|---|---|
| R1 | Where does the page live? | Shop, after Shelf prices. #582 suggested Plan, beside Compare prices. |
| R2 | Does a cheaper store count as paying less? | Yes, in the total, with the part due to changing stores always shown. |
| R3 | Should a person be able to mark a "check" price as right, so that it counts? | No. One real tripling would still swing the total. It stays listed and out of the totals. |
| R4 | Should smaller packs be linked? | Not now. |
| R5 | Should "check" prices also be an inbox row? | Not at first. Revisit if the list proves to be mostly mistakes. |
| R6 | Show produce separately, since it swings with the season? | Not at first. The movers list names the items. |
| R7 | Are 2%, half and double, 24 months and 30 purchases the right limits? | Yes, as starting values. A local trial gave steady 12-month totals with them. |
