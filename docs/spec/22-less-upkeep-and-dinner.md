# 22 — Less upkeep, and dinner this week

**Status: proposed 2027-01-01. Only UI-11 is approved for building.** It follows a comparison
with similar applications and a count of how one household has used this one. Ten
questions were ruled on that day; the rulings are folded into the text and listed at
the end.

**Why.** The system takes a lot in and gives little back. In one household's history,
1,063 product proposals were decided by a person, and 1,030 receipt and import lines
were matched by hand or in bulk. The shopping list and the trip planner had never been
used. Upkeep is the best-supported reason that people stop tracking anything. So this
document first removes work, then gives a reason to open the system at home.

| Slice | What it adds | Needs | Build only if |
|---|---|---|---|
| **2Z Receipts that file themselves** | A trial, then filing without a person when a receipt meets a written bar | 2C, 2D | Filing starts only after 30 trial receipts in a row were right |
| **5B Dinner this week** | On the web: what can be made, a few picks, and the list filled from them | 5A (`21`) | 5A's accuracy test, or its fallback |
| **UI-11 The weekly review** | About ten questions a week, and a short summary on Home | — | — |

Start 2Z's trial first, because it needs time to gather receipts and changes nothing a
person sees. 5B is the first new thing to use. Each slice gets its own approval.

## 2Z — Receipts that file themselves

### What the history shows

80 committed receipts were compared with their first readings, as counts only.

- **Amounts were read well.** 49 had a date and a total, added up and carried no flag.
  All 49 had the right date, total and item amounts. 40 of them came from one batch of
  similar digital receipts, so this is weaker evidence than it looks.
- **The store was usually missing, not wrong.** 30 had a store placed by the reading,
  and 25 were right. The five wrong ones all came from a short store number found by
  chance in the text, which #274 has since ruled out.
- **Few would qualify today.** Only 14 of 66 active locations have a store number
  recorded. Most receipts will meet the bar only once the phone names the store (`19`).
- **Accepted is not the same as correct.** The final values are what a person accepted,
  perhaps without noticing a misreading. That is why a trial comes first.

### The bar

A receipt meets the bar when all of these hold:

1. **The store is certain.** Either the model read a store number that belongs to
   exactly one active location, and the printed merchant name fits that location's
   vendor; or a person chose the store on the phone (`store_source = person`) and
   nothing printed points elsewhere. A store guessed from nearness, name, address,
   phone number or a number found only in the text is not enough.
2. **The date was printed and read**, is not after the upload, and is not more than a
   year before it.
3. **The total was printed and read**, and the lines add up to it
   (`trust = adds_up`).
4. **Nothing is flagged**, on the purchase or on any line, and no row went unread.
5. **No other purchase may be the same receipt** (`services/same_receipt.py`).

Unmatched items don't count against it. They join To identify, as they do when a person
commits. Lines match themselves only by a code or by wording a person has confirmed, as
today. A suggestion is never taken.

The bar is one function with a version number. Changing it restarts the trial.

### The trial

After `resolve`, a new `file` stage writes one `ingest_stage_result`: whether the bar
was met, each condition's outcome, and the store, date, total and item amounts at that
moment. The receipt then goes to review as it does now. Review doesn't mention the
result, so a person checks as carefully as ever.

Only a receipt that met the bar is judged. One that did not is stored and shown, but
moves the count neither way. When the person commits a receipt that met it, the stored
result is compared with what they committed:

- **Right:** the store, date and total are unchanged. The count goes up by one.
- **Wrong:** any of them changed, then or on a later recommit. The count returns to zero.
- **Left out:** the purchase was removed. It counts neither way.

Changed item amounts are counted and shown apart; they don't restart the count. Receipts
that missed the bar only because a phone number placed the store, being one branch's
own, are tallied apart, so that adding them to the bar later can be judged.

Settings → System shows "Trial: 12 of 30 in a row", with each wrong one and what
differed. At 30 it offers **Turn on**, to an administrator. It never turns itself on.

### Filing

Once it is on, a receipt that meets the bar is committed by the worker through
`commit_purchase`, in the same way as by a person.

- The purchase records that the system filed it, under which version of the bar. Its
  prices carry the person who uploaded it, since `entered_by` must name someone.
- It teaches nothing: no wording is learned, and no product, code or photo is written.
- A failure while filing leaves an ordinary draft in review.
- Filed receipts are listed in the weekly summary and marked **Filed for you** in the
  purchase list for two weeks.

**Undo** is offered on the purchase and in the summary, at any time. It reopens the
purchase (2D), which then waits in review and is never filed by the system again. Until
a person commits it, its prices count nowhere.

**One mistake turns it off.** If a person changes the store, date or total of a receipt
the system filed, filing stops, the trial starts again from zero, and Home says so.

### Acceptance criteria

- **2Z.1** Each condition has a test on both sides of its limit; failing any one sends the receipt to review.
- **2Z.2** A store number shared by two active locations, or one found only in the text, never meets the bar.
- **2Z.3** During the trial no purchase, price, alias or product differs from what the same receipt gives without it.
- **2Z.4** The count can be rebuilt from stored results and commits, and matches what is shown.
- **2Z.5** Only receipts that met the bar move the count: 30 right ones that missed it leave it at zero. A wrong store, date or total returns the count to zero, including one corrected by reopening later.
- **2Z.6** Filing stays off at 30 until an administrator turns it on.
- **2Z.7** A receipt with unmatched items files, and those items appear on To identify.
- **2Z.8** After Undo, no price view, recipe cost, trip plan, price change or saving uses the purchase, and recommitting it unchanged brings back the same prices without duplicates.
- **2Z.9** The worker running the stage twice files the receipt once.
- **2Z.10** A second photo of a filed receipt goes to review, naming the first.
- **2Z.11** Correcting a filed receipt's store, date or total turns filing off and says so on Home.

## 5B — Dinner this week

5A (`21`) guesses what is probably at home. 21 first shows that on the phone, under
Cook (6G). 5B shows it on the web, where the server can always be reached at home, so
dinner doesn't wait for 6E. 5A therefore moves ahead of 6E, and brings the `staple`
flag and its one-time confirmation with it.

**The page** is Dinner, under Cook, for the kitchen in the switcher.

- **What can be made** uses the three groups of 6G: probably everything, missing one
  thing, missing two. One *maybe* ingredient puts a recipe under "Check first". Filters
  are time, tags and not cooked lately.
- **This week** holds the recipes someone picked, usually two or three. There are no
  dates and no calendar. A pick leaves when it is cooked or taken off, or quietly after
  two weeks.
- **What's missing goes on the list.** Picking a recipe adds its missing ingredients to
  the kitchen's list. Today `from-recipe` (`17`, 4A) adds every line, so 5B extends it
  to take the ingredients to leave off. Without that field it works as now. Ingredients
  left off because they are *probably* at home are named, and one tap adds them.
- **Cooked it** records the day, and asks "Anything used up?" with nothing ticked (`21`,
  Q3).
- **Have / out** works from any ingredient on the page, as in 5A.

Price is shown where a recipe has one, and never decides the order: few recipes have
every line priced.

**If 5A fails its accuracy test twice,** Dinner starts from ingredients the person picks,
as 21 says, and the rest stays the same.

**With the phone.** 6G later shows the same picks offline. Picks, cooked days and
corrections are kept once, on the server, whichever screen they came from.

### Acceptance criteria

- **5B.1** The groups match 6G's rules for the same guess, and name every missing or *maybe* ingredient.
- **5B.2** A recipe with an unmatched ingredient says so and is never in the first group.
- **5B.3** Picking adds each missing ingredient once. Taking the pick off removes only unticked items that it alone added.
- **5B.4** Ingredients left off are not on the list, and are named with the reason from 5A. Adding a recipe from its own page still adds every line, as in 4A.
- **5B.5** Two people picking the same recipe make one pick.
- **5B.6** "Cooked it" twice on one day records one cooking, and with nothing ticked changes no guess.
- **5B.7** Changing kitchen changes the guess, the picks and the list together.
- **5B.8** With no purchases, the page explains what it needs and offers to start from picked ingredients.
- **5B.9** No cost or plan changes with the guess, and no wording calls food safe or unsafe.

## UI-11 — The weekly review

**Approved for building 2027-01-02** (#688), in three parts: choosing the questions; the
review page; then Home's count and summary.

Needs you can show more than twenty kinds of work. The weekly review picks a few
questions and leaves the rest on their own pages.

**Ten questions.** Each week, at most ten are chosen, those that help most first:

1. a question that blocks the cost of a recipe picked in 5B or cooked lately;
2. one about a product bought on two or more days in the last year (#592's rule);
3. one that settles the most lines or recipes at once.

The first version draws on four kinds: a receipt line to identify, a product proposal, a
missing pack size, and a recipe name. Each is answered in place with the same actions as
its own page, plus **Skip**. Answering one doesn't bring another, so the review can be
finished. "Ten more" is there for someone who wants it.

**How they are chosen.** The first look in a week, which starts on Monday in the
household's timezone, chooses the questions and keeps them (`weekly_question`). What is
still open is read from each page's own tables, never stored. Order 1 above waits until
cooked or picked recipes are recorded, so for now order 2 comes first. A receipt's
wording counts the days its own lines were bought, and a proposal those of its product or
of the lines it was clipped for. When a proposal was clipped for some wording, only the
proposal is asked, since accepting it answers both.

**What is never held back:** receipts waiting for review or that couldn't be read,
backups, and filing turned off. These show on Home at once, as today, and aren't counted
in the ten.

**Fading.** A question unanswered for eight weeks after the review first asked it fades
(one that was never asked has had no chance to be answered, so an old backlog doesn't
vanish at once): it leaves the review and every
count, and stays on its own page under "Older". It never fades while a product it
concerns was bought on two or more days in the last year, or a recipe needs it. Skip
puts a question off until the next week and doesn't fade it sooner. A faded question
comes back when its product is bought again. Nothing is deleted or decided.

**The count on Home** is what is left of this week's questions plus what is never held
back. After weeks away it is still at most ten plus those.

**The summary** sits on Home for the week: receipts filed for you, each with Undo;
anything to check; and one useful fact, such as a price that rose on something bought
often (2Y). It needs no outside service. Later the phone app can show it as one
notification a week. Until 2Z files receipts, it holds only the fact: last week's
biggest rise (`10`, Home). Showing faded questions under "Older" on their own pages is
still to come; they are already out of every count.

### Acceptance criteria

- **UI-11.1** The same data gives the same questions in the same order for a given week, in the household's timezone.
- **UI-11.2** Answering or skipping removes one question and adds none. "Ten more" adds up to ten.
- **UI-11.3** An answer here has the same effect as on the question's own page, and answering there removes it here.
- **UI-11.4** A question fades after eight weeks and not before, however often it was skipped. One protected by a purchase or a recipe doesn't fade.
- **UI-11.5** A faded question is in no count, can still be answered on its page, and returns when its product is bought again.
- **UI-11.6** A receipt that couldn't be read shows on Home at once, whatever the week's questions.
- **UI-11.7** After eight weeks unused, the count is at most ten plus what is never held back.
- **UI-11.8** Home stays within its pinned query counts (#327).
- **UI-11.9** With nothing left, Home says so, and an error never looks like an empty review.

## What changes in the rules

Non-negotiable 8 in `CLAUDE.md` now reads:

> A receipt may commit itself only when it meets the written bar, is listed for review,
> and can be undone. Any other receipt waits for a person. An unresolved receipt line
> never blocks the rest of the receipt. Product captures and helper answers become
> proposals; only a person's accept writes products, identifiers, listings or photos, or
> prices from a capture or a helper.

The bar is the one in 2Z. Until that is built and turned on, a person commits every
receipt, as now.

## Not in this document

- **Where the money goes** (spending by month, store and category) and **a recipe from
  a link** come after 5B, and need their own short specifications.
- **Trips and flyers** go on as `17` and `18` say, with the gates on #552, #553 and #554
  unchanged.
- **A list that suggests what you usually rebuy** is tested against past purchases
  before it is specified. In a field study of ten homes, predicting use from past use
  was often wrong, and people found the list made from it of limited value.
- **Receipts by email** won't be built.
- **Inviting others to the list** waits until the list is in use.
- **Pantry quantities, nutrition and ordering online** stay out.

## Is it working?

As counts only: receipts filed without a person, and how many were undone; questions
answered each week, and how many faded; dinners picked and cooked; and list items added
from picks. If 5B adds nothing to the list in its first four weeks, ask why before
building more on it.

## Rulings (2027-01-01)

- **R1 — When receipts may file themselves.** After 30 in a trial with no wrong store, date or total; the store printed as a number or chosen by a person. One mistake restarts the count.
- **R2 — Undo.** At any time, with filed receipts highlighted for two weeks.
- **R3 — The rule.** Non-negotiable 8 names the bar; only a person adds products, identifiers or photos.
- **R4 — The weekly review.** About ten questions, most useful first.
- **R5 — Unanswered questions.** They fade after eight weeks, unless money or a recipe depends on them.
- **R6 — The first reason to open it.** Dinner this week.
- **R7 — Trips and flyers.** Work continues on both.
- **R8 — Receipts by email.** No.
- **R9 — What an invited person sees.** Decided once the household uses the list itself.
- **R10 — The weekly summary.** On Home, and later a notice from the phone app.
