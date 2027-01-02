# 21 — Phase 6, later passes: the phone in the kitchen and the shop

**Status: proposed 2027-01-01. Not approved for building.** It proposes what follows
receipt capture (`19`) and a light first slice of Phase 5. The research behind it is
in `docs/designs/ios-companion-research.md`. Seven questions were ruled on that day;
the rulings are folded into the text and listed at the end.

Spec 19 makes the phone a camera, a filing drawer and a courier. This document asks
what else a phone can do that the web pages cannot, given that it meets the
household's server only now and then. It starts from three stories:

- **Shop.** Someone is at a shop and the shrimp looks good. What could it become, and
  what else would that take?
- **Cook.** Someone is at home and does not want to shop. What can be made tonight?
- **Capture.** The shopping is done, or something worth keeping is at hand: a receipt,
  a product, a store, a recipe.

Four more came from the research: **use it up**, **at the stove**, **is this a good
price?** and **decide together**.

## Why the phone

**The web pages do not work in a shop.** The list (4A) and the at-the-store page (4C)
need the server, which is on the home network. Away from home, without a VPN, the
phone in someone's hand is the only part of the system that can answer. So the phone
carries a copy of what it needs.

**The workflows feed each other.** Receipts say what came into the house. That gives a
fair guess of what is there, which makes Cook useful. Cooking says what is being used,
which improves the guess, which makes Shop useful, which leads to another receipt.
Nobody keeps a stock list by hand.

## Slices

| Slice | What it adds | Needs | Build only if |
|---|---|---|---|
| **6E Carry** | A copy of the recipes on the phone; browse, search, and Shop | 6C | Spec 19's four-week check shows the app is used |
| **6H In the aisle** | The list offline; price checks; shelf prices | 6E | — |
| **6F At the stove** | Steps, timers, "Cooked it" | 6E | — |
| **5A Probably at home** | The server's guess, its reasons, and corrections | — | The accuracy test passes |
| **6G Cook, and use it up** | What can be made tonight; one weekly suggestion | 5A, 6E | — |
| **6I Capture more** | Products; then recipe links and pages | 6C | — |
| **6J Decide together** | A shortlist that people say yes or no to | 6G | More than one person uses the app |

**Order (2027-01-01, `22`).** Dinner comes first, so 5A is proposed ahead of 6E, for the web
page in 5B. It brings the `staple` flag described under 6E with it. The phone slices keep
their order.

Apart from that, the table is in building order. 6E, 6H, 6F, 5A and 6G are the medium term, 6I and 6J
the longer term. 6E comes first because the later slices need the copy, and because it
answers the shrimp question by itself, before any guessing. 6H follows it because the
household's list goes unused mostly for want of working in the shop (Q7). Each slice
gets its own approval.

## Rules for every slice

- **The phone works from its copy.** Every screen except 6J works in airplane mode. The
  age of the copy is shown wherever an answer depends on it.
- **The phone records what happened; it does not edit.** It sends events ("cooked",
  "out", "ticked"), and the server decides what they change.
- **A guess is never shown as a fact.** It reads "probably", with its reason.
- **Nothing is invented.** Recipes come only from the household's collection. A recipe
  with an ingredient the system has not matched says so.
- **Costs never use the guess.** Costing stays on the price book, as in `07`.
- **No required outside calls**, as everywhere else (non-negotiable 9).
- **No tracking.** Location stays as in `19`: one fix, when the person is using the app.

## The copy

Each part is its own endpoint with its own `ETag`, answering `304` when unchanged, as
`GET /capture/stores` does. A corrected price then does not resend every recipe.

| Endpoint | Slice | Holds |
|---|---|---|
| `GET /api/v1/phone/recipes` | 6E | Recipes with status `ok`: title, path, tags, servings, time, source, steps, and ingredient lines with the ingredient each resolves to |
| `GET /api/v1/phone/ingredients` | 6E | Active ingredients: name, spellings, `category_key`, the kind they belong to, and whether they are a staple |
| `GET /api/v1/phone/at-home` | 5A | Per kitchen: the guess for each ingredient, its reason and its dates |
| `GET /api/v1/phone/list` | 6H | Each kitchen's open list |
| `GET /api/v1/phone/prices` | 6H | Per product and per ingredient: usual price, best recent price, with unit, store and date; barcodes |

Decimals are strings. The collection this was measured on is 301 recipes in 380 KB of
text, so size is not a concern.

**Steps come from the server's parser.** `app/recipes/cooklang` already splits a recipe
into steps of text, ingredients, cookware and timers. The phone receives those pieces
and has no parser of its own, so the two can never read a recipe differently.

**Recipes under `private/` are included**, because they are indexed like any other. The
copy therefore has the same protection as a receipt: complete file protection, and
excluded from device backups. A server that says the phone's token is revoked makes the
app delete the copy. A lost phone that never reaches the server keeps it, behind the
phone's lock.

**Scopes.** `receipts:capture` stays exactly as it is. Two scopes join it:

| Scope | Allows |
|---|---|
| `kitchen:read` | The endpoints above |
| `kitchen:record` | `POST /api/v1/phone/events` |

A phone gains them only when a person connects it again and chooses them, so an app
update never widens what a phone can read.

## Events

`POST /api/v1/phone/events` takes up to 200 events. Each has an id made on the phone, a
kind, the time it happened and the kitchen. The answer gives each one's outcome:
`kept`, `known` (seen before) or `ignored`, with a reason.

- **Sending again is harmless.** The id is the key, with no time limit.
- **One bad event does not hold up the rest.**
- **Time.** An event counts from when it happened, not when it arrived. Phone clocks can
  be wrong, so each request also carries what the phone's clock reads as it is sent, and
  the server shifts that request's events by the difference from its own. A time still in
  the future after that, because the clock was changed in between, is taken as the time
  of arrival.
- **Storage.** Events are facts: an append-only `phone_event` table, listed in
  `backend/app/core/grants.py` with the others. What they lead to is derived and can be
  rebuilt (non-negotiable 5).

## 6E — Carry, and Shop

**Browse.** The app gains a Recipes screen: search by title, ingredient and tag, and
folders as on the web. A recipe shows its ingredients and steps.

**Shop.** One field: "What looks good?" It searches ingredient names and spellings.
Choosing one lists the recipes that use it, fewest things to buy first.

- **Kinds count.** Choosing salmon finds recipes that name salmon, and recipes that
  name only fish when salmon is a kind of fish. Choosing fish finds recipes that name
  one of its kinds, each saying which kind it calls for.
- **What else it takes.** Every other ingredient is listed as *staple*, *to buy*, or
  *not matched*. With 5A it can also be *probably at home*.
- **Negligible lines**, such as "to taste", are never counted as things to buy. A
  recipe used inside another brings its own ingredients.
- **A recipe inside another that can't be followed**, because it is missing, unreadable
  or part of a loop, stops there. The recipe is shown as incomplete and names the part
  that could not be followed, as costing does.
- **When few recipes match**, the screen goes on to "Also seafood": recipes whose
  main ingredient shares the category, clearly apart from the matches. Six recipes in
  the measured collection use shrimp, so a short answer is normal.
- **Taking it further.** "Need these" keeps the missing ingredients as a plain list on
  the phone. From 6H it adds them to the kitchen's list.

**Staples** are ingredients a household always has: salt, oil, flour. An ingredient
gains a `staple` flag, set by a person. The server proposes the first set from how many
recipes use each one, and a person confirms it once. Seventeen names appear in 25 or more of the 301 recipes,
and setting them aside takes the median recipe from 10 ingredients to 6.

### Acceptance criteria

- **6E.1** In airplane mode, after a restart, every recipe in the copy can be found, opened and read.
- **6E.2** Choosing an ingredient lists every recipe with a line that resolves to it, to one of its kinds, or to the kind it belongs to, and no others above "Also".
- **6E.3** Results are ordered by things to buy, then title. Staples and negligible lines never count as things to buy.
- **6E.4** A recipe with an unmatched ingredient says so and is never shown as complete.
- **6E.5** An ingredient used by no recipe says that, and still offers the same category.
- **6E.6** A changed recipe resends the recipes only; nothing changed gives `304` for every part.
- **6E.7** A token without `kitchen:read` gets `403`. A phone connected before this slice keeps capturing receipts unchanged.
- **6E.8** After the server reports the token revoked, no recipe or ingredient remains in the app's storage. Receipts not yet sent do remain.
- **6E.9** The age of the copy is shown on Shop and Recipes.
- **6E.10** Quantities shown on the phone match the web's text for the same recipe.
- **6E.11** A recipe that uses a missing or unreadable recipe, and two recipes that use each other, are shown as incomplete, naming the part, and never as needing nothing more.

## 6H — In the aisle

**The list, offline.** The kitchen's open list can be read, added to and ticked with no
signal. Two people shopping apart do not see each other's ticks until both have synced,
and the screen says so.

**When two phones differ,** the latest event by the time it happened wins, item by
item. At the same moment, ticked wins over not ticked. When both people ticked the same
item, both are named after syncing. A tick for a list that has since been archived is
`ignored`, with the reason. The server's `check` records the time of arrival today, so
it needs to take the time of the event.

**Is this a good price?** Scan a barcode or pick an item, and type the shelf price and
size. The answer compares it per unit with the usual price and the best recent one,
and says where and when those were. With no size there is no comparison (non-negotiable
6). Nothing to compare with is said plainly.

**Shelf prices** can be kept from the same screen. They are sent as an event and become
an ordinary shelf observation when the product and the store are known. Otherwise they
wait in the inbox (non-negotiable 8).

### Acceptance criteria

- **6H.1** Ticks made offline on two phones give the same list whichever syncs first, even when both clocks are an hour ahead. The one exception is a clock changed between the tick and the sync.
- **6H.2** A shelf price noted offline becomes one observation, dated when it was seen, however many times it is sent.
- **6H.3** A barcode the copy does not know can still be kept with its price, and reaches the inbox.
- **6H.4** Every comparison shows the date of the price it compares with.
- **6H.5** Arithmetic on the phone is decimal and agrees with the server's for the same inputs.

## 6F — At the stove

**Steps.** One step fills the screen, with its ingredients and amounts beside it, and
the screen stays on. Moving on takes one large tap or a swipe. Leaving and returning
keeps the place.

**Servings** can be changed. The phone scales the amounts it knows as numbers, and
shows an amount it cannot scale as written. It does not change numbers in the text of a
step, and says so when the two may differ.

**Timers.** A timer in a step is a button. 265 of the 301 recipes have at least one.
Timers use Apple's AlarmKit, in iOS 26 and later: a countdown on the Lock Screen and in
the Dynamic Island, and an alert that sounds through silent mode and Focus.

- It needs the person's permission, an explanation of why, and a widget extension for
  the countdown. Without permission, timers run while the screen is open and say that
  they will not ring otherwise.
- Apple's pages do not say how many can run at once. This is tested on a real iPhone
  before the slice is called done.
- A range such as "8 to 10 minutes" rings at the shorter time and offers the rest.
- All of the collection's 898 timers are unnamed, so the label is taken from the step
  and the recipe's title.

**"Cooked it."** The last step offers it. It records the recipe, the day and the
kitchen. With 5A it also asks "Anything used up?", listing that recipe's
ingredients with none ticked and easy to skip. Cooking alone never marks anything as gone: using
one egg does not finish the box.

On the web, a recipe shows when it was last cooked.

### Acceptance criteria

- **6F.1** With the phone locked and silenced, a timer started in a step rings at its time.
- **6F.2** Two timers started in different steps both ring, each naming its step.
- **6F.3** With permission refused, a timer still counts on screen and says it will not ring when the screen is off.
- **6F.4** The screen does not sleep on a step, and does elsewhere in the app.
- **6F.5** Force-quitting part way and reopening returns to the same step, with running timers intact.
- **6F.6** Doubling the servings doubles each numeric amount exactly, in decimal arithmetic; "a pinch" stays as written.
- **6F.7** "Cooked it" offline appears on the web once after syncing, on the day it was cooked, however many times it is sent.
- **6F.8** "Cooked it" with nothing ticked changes no guess.
- **6F.9** Every step, timer and button works with VoiceOver and the largest text.

## 5A — Probably at home

The server guesses, for each ingredient and kitchen, whether it is there. No
quantities, nothing to fill in. Tiered inventory (`05`) remains the plan for anything
that deserves a count, and can replace the guess one ingredient at a time.

**States:** *probably*, *maybe*, *unlikely*, *unknown*.

**What it uses:** committed purchases, by kitchen through the store's `home_base_id`;
each line's `best_by` and where it is stored (`15`); and how often the ingredient is
bought.

| Case | Probably | Maybe | Unlikely |
|---|---|---|---|
| Bought on three or more days in the past year | Up to the usual gap between purchases | Up to twice the gap | After that |
| Bought less often, with a keep time | The first half of its keep time | The second half | After that |
| A staple | Until someone says it is out | — | — |
| No purchase, or neither a gap nor a keep time | — | — | — (*unknown*) |

Anything kept in the fridge that is past its best-by date is at most *maybe*. These are
starting values, kept in one place and tuned by the test below.

**Reasons** are always shown: "Bought 4 days ago", "You buy this about every 2 weeks;
last bought 3 weeks ago", "Staple".

**Corrections.** One tap says *have* or *out*.

- *Out* lasts until the ingredient is bought again.
- *Have* counts as seeing it that day, so the guess starts again from there. It does
  not last for ever: milk seen in March is not evidence in May.
- A purchase counts from its own date. A receipt reviewed late, for shopping done
  before someone said *out*, does not bring the ingredient back.

**What it can't see.** Food bought without a receipt, and receipts still in review. The
page says how many receipts are waiting, because each is a gap in the guess.

**Storage.** Corrections are facts. The guess is computed from them and can be thrown
away and rebuilt.

**The accuracy test comes first**, before any product code. A read-only script guesses
about 40 ingredients, spread over the four states, and a person checks each against the
real kitchen. At least 8 in 10 *probably* answers must be right. Results are kept outside the repository, and only counts are reported. If it
fails, the values are adjusted once and a fresh 40 tested. If it fails again, Cook
starts from ingredients the person picks instead, and 5A is dropped.

**Running the test (#680).** `kerp at-home sheet` writes about 40 ingredient names, and
keeps its guesses in a second file so they can't sway the answers. Mark each name *y* or
*n* against the kitchen; `kerp at-home score` then prints counts only. Sixteen of the
names are *probably*, since passing depends on them, and fewer than ten answers to those
is too few to judge. A later sheet never repeats a name. Staples are guessed like
anything else, because nothing marks them yet.

### Acceptance criteria

- **5A.1** The same purchases and corrections always give the same guess for a given day; deleting and rebuilding changes nothing.
- **5A.2** An ingredient bought on 1, 15 and 29 March reads *probably* on 10 April, *maybe* on 20 April and *unlikely* on 30 April.
- **5A.3** *Out* holds through later syncs and ends with the next purchase dated after it.
- **5A.4** A receipt committed after *out*, for a purchase before it, leaves it *out*.
- **5A.5** *Have* on an ingredient never bought reads *probably*, then fades by its keep time, and is *unknown* again if it has none.
- **5A.6** Purchases at one kitchen's stores never change the other kitchen's guess. A purchase with no store counts for neither.
- **5A.7** Every *probably* and *maybe* has a reason a person can check.
- **5A.8** Voided, draft and non-food lines have no effect; a merged ingredient keeps the history of both.
- **5A.9** No recipe cost, basket cost or trip plan changes with the guess.

## 6G — Cook, and use it up

**Cook** opens on what can probably be made now, then recipes missing one thing, then
two. Filters are time, tags and "not cooked lately". Only 175 of the 301 recipes give a
time, so the time filter says how many it cannot place.

A recipe is as sure as its least sure ingredient. One *maybe* puts it under "Check
first", naming what to look for. That turns the guess's weakness into one glance in the
fridge.

**Use it up** is one suggestion a week, on a day the household picks: what has the
earliest best-by dates, and two or three recipes that use several of it. It is one
meal, not a list of warnings. In two trials, one planned meal a week from food already
at home cut reported waste by 27% and 33% against a control group. Those figures need
care: the maker of a product used in such meals paid for the study, people reported
their own waste, and after eight weeks the difference from the control group was no
longer significant. Monthly reminders did not help it last, which is why this is weekly.

Best-by dates are about quality, as `15` says. The screen never says food is safe or
unsafe to eat.

### Acceptance criteria

- **6G.1** In airplane mode, Cook lists recipes in the three groups, and each missing or *maybe* ingredient is named.
- **6G.2** Marking an ingredient *out* moves its recipes at once, offline.
- **6G.3** With no purchases at all, Cook explains what it needs and offers to start from picked ingredients; it does not show an empty list.
- **6G.4** Use it up sends at most one notification a week, none when nothing is due, and can be turned off.
- **6G.5** No wording on the screen or in a notification describes food as safe or unsafe.

## 6I — Capture more

**Products.** A barcode, or a photo of the front and the label, sent to the existing
product capture (`13`). It becomes a proposal that a person accepts on the web.

**Recipes.** A link shared from another app, or a photo of a page, goes into an inbox.
Kitchen ERP never writes to `cooklang-recipes`: a person still reviews and commits the
file, converting it by hand. The automatic converter is on hold, and this slice does not
wait for it.

### Acceptance criteria

- **6I.1** A product photographed offline becomes one proposal after syncing, and no product without a person's accept.
- **6I.2** A link shared from another app is kept with no signal, and the phone never opens it.
- **6I.3** A recipe capture changes no file in the recipes repository.
- **6I.4** Photos are stripped of metadata, and no location is sent with them.

## 6J — Decide together

Someone picks three to five recipes for tonight or the week. Others in the household
say yes or no on their own phones. The app shows where people agree, and someone
chooses. The chosen recipe can fill the list and is offered first under Cook.

It is a shortlist, not a calendar. It needs the server, so it is used at home, and says
so elsewhere. Its details wait until 6G is in use.

## Effects on the other repositories

- **`cooklang-recipes`:** `time:` is missing from 126 of 301 recipes. A named timer
  (`~simmer{20%minutes}`) gives a better label than an unnamed one. What people look
  for under Shop, and do not find, says which recipes to add.
- **`kitchen-erp-products`:** could fetch a shared recipe link, as it does product
  pages, if the converter is taken up again.
- **`kitchen-erp-vendors`, `kitchen-erp-brands`:** nothing.

## Out of scope

Quantities and stock counts; nutrition; recipes written by a model; ordering online;
syncing away from home; Android, iPad and Watch. Siri, Spotlight, widgets and models on
the phone are worth another look once 6G is in use, and none is needed for it.

## Is it working?

Four weeks after each slice, as counts only:

- **6E:** how many Shop searches ended with a recipe opened.
- **6F:** how many dinners were cooked from the phone.
- **5A:** the share of *probably* answers that someone corrected to *out*.
- **6G:** how many suggestions were cooked.

The phone counts these itself and sends totals with its events. What was searched for
is never sent.

## Rulings (2027-01-01)

- **Q1 — How sure is *probably*?** The table in 5A, and at least 8 in 10 right before any code.
- **Q2 — Staples.** The server suggests them from how many recipes use each one; a person confirms once, for every kitchen together.
- **Q3 — "Cooked it" and what was used up.** It asks, with nothing ticked, and is easy to skip.
- **Q4 — Two phones and one tick.** The latest wins, by when it happened.
- **Q5 — One app or two.** One app, renamed **Skaf** when 6E ships. The name is short for *skafferi*, Swedish for pantry; the short form is our own, not everyday Swedish. Trademarks have not been checked, and should be before the app is ever published.
- **Q6 — A captured recipe.** Links and photos are kept in an inbox and converted by hand for now.
- **Q7 — Why the list goes unused.** Mostly because it does not work in the shop, so 6H follows 6E.
