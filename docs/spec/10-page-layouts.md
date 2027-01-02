# 10 — Page layouts

This document describes the approved layout of each page. The design canvas (see 08) shows each one as an artboard, named in parentheses. Decision IDs refer to the 2026-09-25 review record.

## Desktop page pattern

Every page follows the same hierarchy:

1. **Header**: an `h1` title in Fraunces, a one-line plain-language description in `neutral-600`, and a single primary action top-right, with secondary actions to its left.
2. **The thing you came for**: search plus the list, table or detail content, taking most of the space.
3. **Creation moves out of the page flow** into a right-side drawer opened by the primary action. Forms never sit above the list they add to.

Main content is left-aligned beside the sidebar with 44–56px padding. List pages may run full width; reading-heavy pages cap around 920px. Confirmations use the shared Notice at the top of the main content (D18). Above it, and only after a redeploy, sits the new-version notice from 09 (#209).

## Home (Home: unified inbox · Home: first run · Home: inbox loading, empty, error)

- **Header:** a time-of-day greeting without a name ("Good afternoon") and a one-line summary, "3 things need you" or "Nothing needs you" (G12), then how many items wait on the current kitchen's list, as a link to it: "2 things need you · 3 on the list" (amended 2026-12-29, #555). An empty list adds nothing. Its Capture button is secondary: the sidebar's Capture, or the phone tab bar's, is the one primary action (issue 247).
- **Reading line:** when receipts, product pages or product photos are being read, one line sits above Needs you: "Reading 2 receipts and 1 product page…". It turns squash, "This is taking longer than usual · Check System", when reading has stalled (G1, D21, PD7).
- **Layout:** two columns, roughly 1.65 : 1.
- **Left, Needs you** (amended 2027-01-02, `22`, UI-11): one card. First the rows that show at once: receipts, then backups when they need a person, oldest first within each. Then one row for the week's questions, "7 questions this week · Answer", which opens `/review`. Then "Can wait (5)", closed until asked for, with a row for each other queue in the server's order (`09`); these are not counted. The footer reads "Receipts come first and leave once they're done. Everything else is asked a few questions at a time, once a week."
  - Each row is a three-column grid: a kind badge, the title with a one-line explanation, and a soft action button. The badge column is as wide as the widest badge shown, with no fixed slot (UI-6.1, issue 247).
  - Kind badges are neutral pills, except "Couldn't read" in the tomato tint (G5) and "Careful look" in squash (#121).
  - Aggregate rows carry their size in the title (G6).
  - A footer line explains what the inbox is.
- **Right column:** Recent purchases, with the "{kitchen} list" panel above it once Plan is built (Phase 4 review, 2026-10-12, L5; laid out under Plan below). The panel is desktop only. Once 2X is built, a "This week's offers" card sits between them (`18`, UI-9.1): the current kitchen's linked offers grouped by store, one line each with the price as printed and its dates, hidden when there are none. Each line ends in "Add to list", which adds that product with no amount and turns into "On the list" in place; a product already waiting there reads "On the list" from the start (amended 2026-12-29, #555).
- **Last week** (`22`, UI-11), above Recent purchases: the biggest price rise last week, Monday to Sunday, on something also bought in the year before, at the same store, with both prices as on Price changes and a link there. A rise from a sale price is left out. Hidden when nothing rose; an error says so. Receipts filed for you join it with 2Z.
- **States:**
  - Loading: skeleton rows, with the badge hidden.
  - Empty: "Nothing needs you", a sentence of context, and a link to Capture. With the week's questions done and more waiting, it says so and offers "Answer more". "Can wait" stays below it.
  - Error: a tomato alert "Couldn't load what needs you" with Try again; the nav badge shows "!" (D6).
- **First run (T11, G7):** until the first committed purchase, Home shows "Set up your kitchen" with two numbered steps:
  1. Drop a pin where you shop (open the Vendors map view).
  2. Record what you bought.

  Whenever the inbox has rows, they render above the checklist.

## This week's questions (UI-11, `22`)

Route `/review`; no nav item, reached from Home's questions row and the search palette. It is a task screen, so a phone shows no tab bar and the page has its own "Back to Home". Title "This week's questions", description "At most ten a week, the most useful first. What you skip comes back next week."

- **One at a time:** the question as a heading ("What is “HC OATS”?", "What size is the pack of Bread flour?"), then how many are left, where it came from and why it was asked, then **Skip until next week**.
- **The same form as its own page:** To identify's card, product review's form, the quick pack editor with "Weigh one instead" for a pack counted in pieces, or the recipe name's row. What an answer teaches (an item code, a printed barcode) is offered above the next question.
- **After an answer or Skip** the next question shows at the top and its heading takes focus. Answering never adds a question.
- **Answered elsewhere:** "This one was already answered." with Next question.
- **Finished:** "That's all for this week", with "Ten more" (or how many there are) as the secondary action; "Nothing left to ask" when there are none. Older questions are counted in the same sentence.
- **Errors:** the page or one question that can't load says so with Try again, never as finished. A question that can't load can still be skipped.

## Shop: purchases (Shop: purchases)

- **Header:** "Purchases", with secondary "Scan a receipt" and primary "New purchase" (UI-2.14).
- **Filter:** a status segmented control: All, Drafts (with a count), Reviewed, Committed. Newest first by purchase date, not by when a purchase was entered (#291).
  - All excludes voided purchases. Only when voided purchases exist does the page description add "Removed purchases are under Show voided." (issue 247).
  - When voided purchases exist, a link under the list, "Show voided ({n})", sets `?status=voided`. The count uses the first page, like Drafts, capped as "50+". That view offers "Back to all".
- **Find:** a search field, "Find a store or item", beside the status control (#292, approved 2026-10-09).
  - Each word must start a word (so "sage" never finds "sausage"). Words that aren't in the store's name or location must all be on one line, in its receipt text or product name, so "blueberries" finds every trip that bought them and "honey sage" finds a line of both, not a trip with one of each (2026-10-09). Amounts are not matched, and there is no date-range filter: sorting by Date covers that (2026-10-09). Matching is on the server (`GET /api/v1/purchases?q=`), case- and accent-insensitive, and a purchase appears once however many lines match.
  - It combines with the status control and with Show voided, and is kept in the URL (`?q=`). Typing waits 300 ms before asking.
  - With a search, the description line reads "{n} purchases match" (capped "50+" like the Drafts count) once the search has answered, and "Finding “{q}”…" while the rows of the previous answer stay on screen (#304), and the filtered-empty state says "No purchases match “{q}”" with Clear search, distinct from the empty list (UI-3.11).
- **Sort:** the Date, Where and Total headings are sort buttons (#292).
  - Date sorts by when the purchase was made, newest first by default; Where by store, then location, A to Z; Total by the purchase total, largest first on first click. A second click reverses. Ties fall back to newest first.
  - The sorted heading carries `aria-sort` and an arrow; the others show none. The choice is kept in the URL (`?sort=date|where|total&dir=asc|desc`); the default, date descending, is left out of the URL.
  - Sorting is on the server with a keyset cursor on (sort value, id), so the order holds across "Load more". From, Lines and Status are not sortable: the status control already covers status.
  - Reading rows (receipts still being read) show above the list only in the default order with no search, since they have no date or total yet.
  - Below 1024px, where the table is a list, a "Sort by" select offers Newest, Oldest, Store A–Z, Largest total and Smallest total.
- **Table:** Date, Where, From (Receipt / By hand), Lines, Total and Status.
  - A draft without a location reads "Location needed" in squash.
  - Receipts being read appear as rows with a Reading pill (G1).
  - A receipt purchase's Status cell carries its trust badge beside the status; a held draft shows "Careful look" in place of the status (issue 122).
- **Empty:** "No purchases yet" with Scan a receipt and New purchase.

## Shop: receipt review (Shop: receipt review)

- **Breadcrumb:** Shop / Purchases.
- **Header:**
  - Title "Receipt, {date}" with its status badge.
  - Meta line: lines read, the receipt total, and how many lines are matched.
  - Primary: "Commit purchase". It stays disabled with a reason ("Choose where you shopped to commit") until a location is set.
- **Where you shopped:** location candidates read from the receipt as chips, plus "Somewhere else…".
  - Once a location is saved, if the header read a store code that location lacks, a quiet line under the location offers it (1F): "Printed on this receipt:" and the printed line in monospace, with other long numbers shown as ••••, then "Remember {code} for {location}". It is offered only for a code that reads like a store number: printed in the top quarter of the receipt right after a store label ("STORE #0412"), on a line that names no member, card, loyalty, rewards, account or phone, and held by no other branch of the vendor. Saving reads "Remembered {code} for {location}." in place; a failure says why and keeps the button. It is not offered once the purchase is committed.
- **Lines:**
  - A segmented filter: "Needs you n" and "All n".
  - Columns: what the receipt says (monospace), what it was read as (quantity × price), and the product. The product column shows either suggestions as soft buttons or "Choose a product" / "Ignore line".
  - **Kitchen supply (04, 2T, #262):** an item line's actions are Choose…, Ignore, Kitchen supply, Re-resolve, Edit and Delete. Kitchen supply (or the key `s`) opens the choices where the product picker opens, in a full-width row under the line (on a card, in place of the product): "Kitchen supply: which kind is line 4?", the hint "For cooking and storing food. Cleaning, serving and appliance supplies: use Ignore.", one button per category with its label and what it covers ("Wraps and papers" over "foil, parchment, wax paper, plastic wrap, beeswax wraps"), and Cancel. Focus goes to the first category; Escape or Cancel closes the choices and returns focus to the line. Choosing one marks the line and closes them. A supply line shows its category ("Wraps and papers") where a product would be, with a "kitchen supply" badge and who marked it; it is not a Needs you line and is not counted in "to identify". A suggestion that would mark a supply reads "Kitchen supply: Coffee and tea filters", and Enter accepts it like any other.
  - The table lays out at fixed widths (#, Parsed and Actions set, Product 30%, the receipt text the rest), so a long suggestion or flag never squeezes the receipt text or pushes Actions out of the card. A line's kind and flags sit under its receipt text. The line editor and the product picker each take a full-width row under their line. The receipt image is beside the lines from xl; from lg to xl it sits above them, so the table has the width (QA 2026-10-12).
  - The keyboard shortcuts are listed under the table.
  - A line that fails to save shows its error inline and keeps the input.
  - **Correct the lines (#182):** a secondary "Correct the lines" beside the line count swaps the list for one editable table, a row per line: number, receipt text, quantity, unit, line total and kind, with "Add below" and "Delete" on each row and "Add a row at the top" above it. Tab moves between cells; Enter in a cell adds a row below and puts the cursor in its receipt text. Above the rows, "Lines add up to $X; the receipt says $Y." updates as you type and ends "Adds up." in olive, "Off by $Z.", or, past the careful-look share, "Off by $Z: still a careful look." on a squash ground. A discount or deposit keeps the item it was attached to while that row is still an item, otherwise it attaches to the nearest item above. "Save lines" sends everything at once and the Notice says "Lines saved: n lines."; an empty new row is dropped, and a row without a line total is named ("Row 3: a line total is required.") and nothing is sent. Cancel or Escape with typed changes asks "Discard your corrections? What you typed will be lost." with focus on Keep editing. While the table is open, Commit is disabled with "Save or cancel your corrections before committing." and the single-key shortcuts are off. At every width each row is two rows (04, 2S): the receipt text across the full width, with "Printed:" and its OCR row, "On line n" for a saving or deposit, and "Already in the price: −$0.49, not counted. Type an amount to count it." under it; then quantity, unit, line total, kind and the row's actions, two to a row below 640px.
- **Why the lines are off (04, 2S):** when the lines miss the printed total, a squash panel above the header and lines, titled "The lines are off by $X", replaces the ordinary mismatch line. It says which side to trust: "The total matches what was paid, so a line is off." when the printed payment agrees with the total, otherwise to compare the lines with the photo and correct the total in the header only if it was misread. Then the sums: items, savings, savings already in the prices (not counted), deposits and fees, tax, what the lines add up to and the receipt's total. Then, when the receipt prints them, its own checks against the reading, each marked agrees or disagrees: what was paid, the savings total, the number of items. Then the shapes the gap matches, each with a button that makes the correction, which a person can undo on the line: every counted saving is exactly the gap ("Count them as already in the price"); one saving, corrected by one misread digit, makes the savings agree with the printed total ("Use $1.15 on line 6"); a weight or count row left on its own fits the item beside it ("Join line 4 to line 3 (0.07 lb = $0.63)"); one line comes to exactly the gap ("Show line 7", or for a saving "Count it as already in the price"). Saving a header total that only makes the lines add up asks once: "This makes the lines add up by changing the total, not a line. Is the receipt's total really $X? Save again to keep it."
- **Each line in review (04, 2S):** under what the model read, "Printed:" and the OCR row it was matched to, in monospace, when that row says more (usually the code and prices the model left out). A saving already in its item's price shows its amount struck through with "already in the price, not counted", and "Count it again"; a counted saving offers "Already in the price". A saving the reader meant to attach but could not asks "Which item is this saving for?" with the two items above it as buttons, and is a Needs you line. "parent inferred" shows only when the saving is not attached to the item right above it. A weight or count row on its own that fits exactly one neighbour says "Fits line 3: 0.07 lb × $8.99 = $0.63." with "Join to line 3". A word on an item line one edit from a word in the catalog offers "FRESMO: maybe FRESNO?", which changes the line's text only.
- **Reading down the lines (04, 2S):** while the lines miss the total, each line's amount shows as it counts (a saving with its minus, "−$0.50"), with "so far $X" under it: the lines' sum through that line, in printed order. A line where the sum already equals the receipt's total, with lines still counting after it, says "the receipt's total". Under the last line, "The lines add up to $4.92; the receipt says $6.57, $1.65 short." The line count beside "Lines" and "to identify" leave out rows kept at zero (an unjoined weight row is not an item). On a receipt read before printed rows existed, the panel first offers "Re-check the lines", which runs today's line rules on the same reading and opens the re-read.
- **The receipt photo (04, 2S):** "Zoom out", "Zoom in" and the zoom level above it; zoomed, the photo loads at full size inside its frame, which a pointer drags and the arrow keys scroll. From lg, "Side by side" gives the photo half the page while lines are checked against it. Where the reading found the current line's printed row (04, 2S, issue 380), a neutral outline marks it on the photo and the zoomed frame scrolls to it as the current line changes; clicking a row on the photo makes its line the current one, and dragging still pans. A line whose row wasn't found has no outline, and nothing is drawn until the photo has loaded. The outline is information, not an action, so it is neutral, dark on the paper in either theme.
- **Re-read the lines (04, 2S, #272):** a secondary "Re-read lines" beside the line count, on drafts and on committed receipt purchases, opens a small panel with three choices. "Re-check the lines" ("Runs today's line rules again. Instant, no model.") is shown only when the reading kept the reader's answer; "Read again" ("Asks the model to read the receipt text again. Takes a few minutes.") and "Transcribe again" ("Reads the receipt image again, then its lines. Use it when the text was cut short. Takes a few minutes."; #491) always are. Choosing one goes to the re-read page. While a re-read is open the button reads "Re-read in progress" or "Re-read ready" and goes there.
- **A committed purchase (04, 2T):** its summary gains "Kitchen supplies $4.29" beside Total, Computed total and Tax when any line is a supply; a supply line's product cell shows the "kitchen supply" badge and its category, and its Observation cell is empty, as an ignored line's is.
- **After commit (G9):** the page stays and turns Committed, with the Notice "Committed. n prices added to the price book." If other drafts remain, "Next draft" becomes the primary action.
- **Held for a careful look (#121):** a squash alert above everything: "This receipt needs a careful look", then "Lines add up to $41.20; the receipt says $12.85." and how many flagged lines are shown first. The "why the lines are off" panel follows it. Lines with a price flag (`not_in_scan` among them) or footer text come first at every width, and the first of them is current. Commit works as on any draft. On Purchases the status badge reads "Careful look" in squash in place of Draft.
- **Read from the text scan (04, 2O):** when the image transcriber was configured but could not read this receipt (`ocr_fallback`), a quiet neutral line under the header says "Read from the text scan: the image reader wasn't available." It is information, not a warning: the lines are reviewed as usual, and it is not shown once the purchase is committed.
- **Phone (G18):**
  - One line per card: receipt text, what it was read as, and suggestion buttons at 44px.
  - "Needs you" lines come first.
  - Commit is anchored in the thumb zone.
  - The keyboard shortcuts are hidden.

## Re-read the lines (04, 2S, #272)

Route `/shop/purchases/{id}/reread`.

- **Breadcrumb:** Shop / Purchases / Receipt, {date}.
- **Header:** title "Re-read lines", description "What today's reading would change. Nothing changes until you apply it." Primary "Apply changes"; secondary "Discard".
- **Waiting (Read again):** "Reading the receipt again…" with the reading line's progress; the page updates on its own when the proposal is ready. Failed: a tomato Alert with the reason and "Try again".
- **Summary:** "Adds up now." in olive, or "Off by $Z now (was $W).", then counts: "4 changed, 1 added, 2 removed, 3 kept as you left them."
- **Changes**, in receipt order, one row each: the receipt text in monospace; Changed shows each field that moves, before struck through in neutral and after beside it; Added and Removed are labelled in words, not only by colour; Kept rows say why ("You edited this line", "You added this line", "You removed this line") and are quiet.
- **Committed purchases:** a neutral line above the changes: "Applying reopens this purchase. Its prices change when you commit it again."
- **No changes:** the page says "Today's reading matches these lines." with "Back to the receipt".
- **Stale (409 `reread_stale`):** "The lines changed since this re-read. Re-check or read again to see what would change now." with both actions.
- **After applying:** back on the purchase page with the Notice "Re-read applied: 4 lines changed." (committed: "…Commit to update its prices."). After discarding: the Notice "Re-read discarded."
- **Phone:** each change is a card with the receipt text full width and before/after stacked; Apply is anchored in the thumb zone.

## Re-check older readings (04, 2S, issue 382)

Route `/shop/receipts/recheck`, reached from the inbox row "3 drafts were read with older rules"; no nav item.

- **Breadcrumb:** Shop / Receipts.
- **Header:** title "Re-check older readings", description "Drafts read before today's line rules. A re-check runs them on the same reading, instantly and with no model. Nothing changes until you apply a re-read." Primary "Re-check 3 drafts" while any wait; it reads "Re-checking…" while it runs.
- **Waiting:** "3 drafts were read with older rules. Committed purchases are left out: re-read those one at a time from their page."
- **After re-checking:** the Notice "Re-checked 5 drafts: 2 would change, 3 already match." (and "1 couldn't be re-checked" when one was skipped).
- **Would change:** a section listing every draft with a re-read ready with changes, oldest receipt first, one card each: "Lantern Row Grocery receipt from Oct 3, 2026" (the date alone before a store is chosen), then the counts and what the sum would come to, "2 changed, 1 added · Adds up after" or "1 removed · Still off by $0.40 after", and "Review", which opens the re-read page for that draft. Applying or discarding it there takes it off the list.
- **Nothing to do:** an empty state, "No draft waits for a re-check", with "Back to Home". An error loading the count is an error, never this empty state.
- **Phone:** the cards stack, the text above "Review"; "Review" and the primary action are 44px.

## To identify (2D, 2I)

Route `/shop/receipts/identify`; no nav item, reached from the inbox. Title "To identify", description "Receipt lines that don't have a product yet. Match one and the vendor's wording is learned." Primary "Name the new products" (bulk naming) once three groups wait; "One at a time" returns.

- **Filters:** Wording (word starts, in the wording or a line as printed), Store with each store's group count, and Order (newest first, most lines first, A–Z), all in the address. "Showing 25 of 112 groups (288 in all)", then "Show 25 more (87 waiting)". Nothing kept: "No lines match" with Clear filters.
- **Each group:** the wording in mono and "at <store>", its line count; each line's date (a link to its purchase), its printed text when it differs, and total. Then, when they apply:
  - "Search <store> for "<brand name>"", the store's search page in a new tab;
  - "Clip a product page for these lines", which becomes "The next product page you clip is for these lines.", or "Clipped: <title>, waiting for review · Review it";
  - "Also waiting at <store> (n). Show them together".
- **Answering:** the Product picker (with New product), Ignore and Kitchen supply; "Maybe one you have: Use <product>" buttons; "Apply to all n" or one line. An answered group leaves, and focus moves to the next group's product box.
- **Phone:** filters stack; every button and link is 44px.

## Removing lines and purchases (#72, #74)

Behaviour is in 04, 2H; this is what the screens say. The server's `removal` preview drives every sentence, so the page never predicts on its own.

**Remove purchase, at the foot of the purchase page.**

- A quiet section after the lines, headed "Remove this purchase". The header keeps Edit and Reopen on committed purchases, and review keeps Commit in its sticky bar.
- **A committed purchase's header line (issue 247)** says what its actions do. A purchase entered by hand: "Edit corrects it here and records again any price that changes. Reopen sends it back to review before you commit it again." Others: "Reopen sends it back to review, where you can correct its lines and commit it again." Its Status reads the badge, then how it came in: "Committed · entered by hand", "· read from a receipt" or "· imported".
- **Touch targets (issue 246):** the summary's location link and each line's product link have a 44px hit area below `lg`.
- The line under the heading depends on `removal.outcome`:
  - void: "It's in the price book, so its {n} price(s) will be voided. You can restore it afterwards."
  - delete: "Nothing from it reached the price book, so it will be deleted, along with its receipt photo." Without a photo, the sentence ends at "deleted."
- The trigger is a tomato-text secondary button, "Remove purchase".
- **Confirm:** an inline tomato-tinted panel.
  - It is a `role="group"` labelled by its heading, "Remove the {vendor or location} purchase from {date}?", or "Remove this {date} receipt?" when there is no location. The outcome sentence follows.
  - The buttons are "Remove purchase" (tomato fill) and "Keep it". Opening moves focus to "Keep it", and "Keep it" returns focus to the trigger.
  - While pending, the button reads "Removing…" and both are disabled.
  - An error shows a tomato Alert inside the panel. The panel stays open, and focus moves to the Alert. A 404 on a repeated request counts as success.
- **While reading:** "Remove purchase" is disabled, with the line "You can remove it once it's been read." A `409 still_reading` from a race shows the same sentence.
- **After a delete:** the page replaces itself with Purchases and the Notice "Purchase removed.", adding " Its receipt photo was deleted." when one was. Opening the old link shows "This purchase doesn't exist. It may have been removed." with a link to Purchases, not an empty page.
- **After a void:** the page stays and becomes the voided view, and focus moves to its Notice.

**Voided purchase.**

- Read-only, with a neutral "Voided" badge and no Edit, Reopen, Commit or Remove; Restore is the one action.
- The first element is an info Notice (`role="status"`): "Removed {date} by {name}. Its {n} prices no longer count in the price book."
- The lines table is read-only, and its Observation column reads "voided".
- **Restore (#210):** a quiet section at the foot, headed "Restore this purchase", with the line "Restoring brings it back to review. Its prices count again once you commit it." and a secondary "Restore purchase" button.
  - Confirm is an inline neutral panel, a `role="group"` labelled "Restore the {vendor or location} purchase from {date}?", or "Restore this {date} receipt?". Its buttons are "Restore purchase" (primary) and "Cancel"; focus goes to Cancel, and Cancel returns it to the trigger. An error shows an Alert in the panel, which takes focus.
  - After restoring, the page becomes review and the Notice reads "Restored. Commit it to put its prices back in the price book."
  - When `restore_blocked` is `read_again`, the line reads "Its receipt was uploaded again, so it already has a newer purchase. This one stays removed." and there is no button.

**Removed lines.**

- **Review:** Delete stays one click for a line that was never recorded. A recorded line asks inline in its row, "Delete line {n}? Its price is voided.", with Delete (tomato) and Keep it. Focus goes to Keep it, and back to the row on cancel. No keyboard shortcut deletes.
- **Manual edit form:** when removed lines include recorded ones, a squash line above Save reads "Saving voids {n} price(s) from removed lines." The Notice after saving reads "Saved. {n} price(s) from removed lines were voided."
- A muted caption, "{n} line(s) removed", sits under the lines table on the committed, voided and review views.

**Receipts.**

- **Upload history** replaces the flat Jobs list (issue 122). Uploads are listed newest first, each headed by its date and time and a line such as "12 receipts · 2 uploaded before · 4 being read". Under that are three counts: Add up, To check, Couldn't read. A zero shows as a dash, in neutral, never a warning colour.
- Each receipt row shows its thumbnail, status, trust badge, upload date (the last upload, so a receipt read again shows that day), and once read its store, total and line count ("Gullwing Grocer · $9.80 · 3 lines"). A file seen before reads "uploaded before".
- Until the store is known, a row's thumbnail is a wide crop of the top of the page (160×96), large enough to read the printed store and date, so receipts sent together can be told apart while they wait or after a failed read. Once the row names the store it shrinks to 48×64. Each thumbnail's link says which receipt of the upload it opens ("receipt 2 of 4") (#457).
- **Trust badge** (also on Purchases and Needs you): a mark and words, never colour alone. "Adds up" is olive with a tick. "Check the lines · off by $0.30" is squash. A held draft reads "Careful look · off by $5.60", also squash. "Couldn't read" is tomato with a cross. A purchase entered by hand has none.
- A failed read with no purchase shows a tomato secondary "Remove" on its row. It confirms inline: "Remove this receipt? Its photo is deleted.", with Remove and Keep it.
- Removed receipts don't appear. Uploading one again shows the Notice "This receipt was removed before; it's being read again."

**A receipt already read (#602).** Above a purchase in review that matches another (04, 2H), a squash alert reads "This may be a receipt you already have." with "Another purchase has the same store, date and total. Committing both counts its prices twice." It lists each match as a link by its date and time, with its status and "Not the same receipt" (secondary), which hides that pair for good. "Remove this one…" (secondary) moves to the Remove purchase button at the page's foot, where removal is confirmed as usual. Commit stays as it is. When the check fails, a line says "Couldn't check whether this receipt was already read."

**Price records.** A voided price from a purchase shows "Voided: {reason}" and a link, "Open the purchase". The removal reasons are fixed text ("purchase removed", "line removed") and are not typed, by design.

**Phone (below 1024px).**

- The section starts with a divider and an h2, "Remove this purchase".
- Its bottom padding is at least the sticky Commit bar plus the tab bar, so it scrolls fully clear.
- Its buttons are full-width at 44px and stacked, with "Keep it" below "Remove purchase", nearest the thumb.

## Shop: price changes (2Y, `20`)

Approved 2026-12-29; built in 2Y-1. Route `/shop/price-changes`, after Shelf prices in the sidebar and under More on phones. The figures and their limits are defined in `20`.

- **Header:** "Price changes", with the line "What you bought again in the last 12
  months, compared with the time before." There is no primary action.
- **Summary:** "120 bought again: 38 cost more, 57 about the same, 25 cost less."
  Each count filters the list below. Then "You paid $21 more than at last time's
  prices (+1.9%)."
- **Store line,** when any purchase was at another store: "$18 of that at the same
  store, $3 from buying somewhere else." A cheaper store is a real saving, but it
  isn't a price that fell, so the two are never blended silently (`20`, R2).
- **What moved most:** the movers, by dollars. Each row has the product, both
  dates, both unit prices, the effect, and "on sale" beside a sale price, because
  a sale ending is not a price rise. The row opens the product's price history.
- **Prices to check:** hidden when empty. "3 prices more than doubled or halved.
  They're left out of the totals. If one is a mistake, correct the purchase."
  Each row links to both purchases, where a wrong quantity or unit can be
  corrected. A price that is right stays listed and left out (`20`, R3).
- **Everything else:** the full list, with the group and store filters.
- **Footnote:** the coverage and what was left out: "Covers 62% of grocery
  spending in this period. Left out: 4 that couldn't be compared, 11 last bought
  over two years ago, 2 alcohol."

**Thin data.** With 1 to 29 counted purchases, the page shows the counts and the
list, and in place of the total and the store line: "Totals appear after 30 repeat
purchases. You have 12." When things were bought again but none could be counted:
"Nothing to total yet", with Prices to check, the list and the footnote still
shown, so the reasons can be seen and mistakes corrected. "Nothing bought again
in the last 12 months." is only for no repeat purchases at all; By quarter, which looks
back further, can still follow it. A failed request is an error, never an empty state.

**Colour.** More and less are both neutral, with a sign and a word. Squash marks
Prices to check; olive marks a sale price; blue is only for links and controls.

**By quarter** (2Y-3), after What moved most: one bar for each of the last eight
calendar quarters, split top to bottom into cost more, about the same and cost less,
in three neutral shades with a legend. A part of 12% or more carries its percentage.
Under each bar are the number of purchases and the quarter, with "so far" on the
current one. "Show the numbers" opens the same figures as a table.

**The CPI** (2Y-2), under the summary when it is on: a card headed "The Consumer Price
Index, for context" with the yardstick, the published figures, then their source, the
day they were retrieved and the BLS statement, as described in `20`. "About these
figures" opens the known differences and what BLS is told. Before the first fetch the
card says the figures haven't been fetched yet; when the CPI is off there is no card.

## Cook: recipes (Cook: recipes · Recipe page · Resolve recipe names)

Written at the Phase 3 review (2026-10-09) for `07`, 3E. Recipes are files in a mounted repository that the application never edits, so no Cook page has a create drawer; the one primary action is "Rescan recipes", which runs the scan inline and answers when it is done. Costing is household-wide, so nothing here chooses a kitchen; Phase 4 adds that filter with the switcher.

**Recipes list** (`/cook/recipes`).

- **Header:** "Recipes", with the description "What each dish costs from the price book, and how much of that figure is known." Primary "Rescan recipes": while it runs the button reads "Rescanning…", and the Notice afterwards reads "Rescanned: 2 recipes changed." or "Rescanned. Nothing changed."
- **Names waiting:** while recipe names are unresolved, a line above the list reads "14 recipe names to resolve · Resolve", linking to the resolve page, as the Ingredients list does for skipped rows (DV14).
- **Controls:** a search field matching title and path; a status segmented control, All, Can't read, Missing, with counts; and a completeness control, All, Complete, Incomplete. Both are kept in the URL (`?status=`, `?completeness=`), and `/cook/costing` redirects to `?completeness=incomplete`.
- **Posted prices** (#612): when recipes in the list use a posted price, a line above the controls reads "9 recipes here use a posted price · Prices worth recording". It counts the recipes shown, so a filter changes it.
- **Folder and tags** (#469): under the controls, a trail of the folder being shown ("All folders / mains / pasta") followed by a chip for each folder one level below; and a chip for each tag the recipes use, most used first, the first twelve and then "All {n} tags". Each chip carries its number of recipes. Choosing several tags lists the recipes carrying all of them. A chosen tag is dark neutral, never blue, and always shown. Both are kept in the URL (`?folder=`, repeated `?tag=`), and a row is left out when the recipes have no folders or no tags. When they can't be loaded a line says so with Try again, and the list still works.
- **Table:** Recipe (the title in weight 600 over its path in a neutral caption, with its badges), Servings, Cost (consumed cost, "$12.40" or "$12.40–13.10" for a range, with per serving beneath; both read "at least $12.40" while any counted line has no cost), Basket (likewise), Known ("8 of 10 lines priced", negligible lines left out; squash words when fewer than all), and Indexed (relative time). Rows are ordered by title.
  - Badges always carry words: "Uncommitted" (neutral) for a dirty file, "Can't read" (tomato) for a parse error, "Missing" (squash) for a file no longer there.
  - A provisional snapshot's figures carry the caption "provisional". A recipe with no snapshot yet reads "Not costed yet".
- **States (G11):**
  - No repository (the directory missing, empty, or without `.cook` files): "No recipes found. Point `RECIPES_PATH` at a Cooklang repository, or run `make seed-examples` to start with the example recipes." with Rescan recipes. It is an empty state, not an error, because the application is working as configured.
  - Filtered-empty: "No recipes match 'soup' that can't be read · Clear filters". Tags and folder read "tagged quick and vegetarian in mains".
  - Error: a tomato alert "Couldn't load recipes" with Try again; never the empty state.

**Prices worth recording** (`/cook/recipes/posted-prices`, #612). One row for each product whose posted price a recipe's cost rests on, most recipes first, then most lines, then by name: the product, its ingredient, the posted price with its store and date ("stale" when old), "3 lines in 2 recipes" with the first three recipes linked and "and 4 more", and "Log shelf price", which opens the shelf price with that product chosen and returns here. A receipt does as well as a shelf price. A recipe that uses the product only through another recipe is not counted. Empty: "No recipe rests on a posted price". Errors read as everywhere, with Try again.

**Recipe page** (`/cook/recipes/:id`).

- **Breadcrumb:** Cook / Recipes.
- **Header:** the title, with its badges; a meta line of the path in monospace, servings as written, and when it was indexed. Primary "Rescan recipes". A missing recipe adds a tomato-text secondary "Remove recipe".
- **Layout:** two columns at 1024px and wider, the rendered recipe on the left and the cost table on the right, roughly 1 : 1.4; the cost table takes the wider column because it is the thing you came for.
- **Rendered recipe:** the front matter as a meta block (tags, source, and any other key as "key: value"; the title and servings are in the header and not repeated, and a web address in a value is a link named by its site), sections as h2, and the steps numbered, with ingredient references in weight 600 and their quantity, cookware and timers in neutral, and an ingredient's note in parentheses after it. An ingredient with an alias shows the alias. A line that `kerp recipes lint` has a hint for gets it in small neutral text under its step: "@onion repeats the ingredient from line 2 without an amount. In the file, write @&onion{}." (#434). A `>` note sits between the steps as a neutral aside with a left rule, unnumbered, and the steps keep counting across it. A quantity stored from a fraction is shown as one ("1/3 cup", not "0.333… cup"); a decimal the cook wrote stays a decimal (amended 2026-11-04). It is never editable; the words say where to edit: "Edit this recipe in its file; it updates here on the next scan."
- **Cost table:**
  - A basis segmented control, Latest, Average (90 days) and Cheapest, kept in the URL (`?basis=`); Latest is the default. Switching changes every figure and the price each line used; a basis without a snapshot computes one, with "Costing…" on the totals until it answers.
  - A totals strip: Consumed, Basket, Per serving, Known ("8 of 10 lines priced"), and "12% rests on unconfirmed bridges" in squash when the share is above zero. Known leaves negligible lines out of both numbers (07, criterion 16). While any counted line has no cost, each figure is a floor and carries "at least" in squash above it. One neutral sentence counts the lines costed with no yield: "Yield assumed 100% on 14 lines: no trim or cooking loss is counted for them." (amended 2026-11-04). A provisional snapshot shows a neutral "Provisional" badge with the words "The file has uncommitted changes."
  - Columns: Line (the ingredient text as written, in monospace, like a receipt's), Ingredient (the resolved ingredient as a link, or the 1G ingredient picker labelled "Choose an ingredient"), Quantity (the converted quantity per the unit-display rule, "1.5 lb", with "as purchased" or "edible" when the line's mode is set; a missing yield is counted once in the totals strip rather than captioned on each row), Price used (the unit price per lb, oz, fl oz or each, then the product, vendor and date in a caption; "stale" in squash when older than the stale window; a line priced from an alternative in its note adds "Priced as fern milk: lantern cream has no price.", issue 434, and one costed from the fruit adds "Costed from lime: 1 lime gives 30 ml, an estimate to confirm", linking to the ingredient, issue 524), and Cost (the line's consumed cost, with "2 packs · $9.98" beneath for the basket).
  - Row states, each in words: an unmapped line reads "Needs an ingredient" and its Cost is "—"; an unpriced line reads "No price yet · Log a shelf price", or "Only a posted price, not counted · Log a shelf price" when a product of its ingredient (or its pinned product) has a posted price, which never costs a line (07, criterion 27a; amended 2026-11-15); an unconvertible line reads "Can't convert yet · add density", linking to the bridge editor (G8), or names the measure it lacks ("add a “clove” measure", or "add the weight of one" for a bare count); a negligible line reads "Not costed" in neutral. When the ingredient has a preferred USDA reference whose portions would convert the line, the line also shows "USDA: 1 tsp = 2.3 g" with a secondary "Use it" button: it stores that density or measure through the USDA review on Needs a bridge (source usda), but unconfirmed, since only the one value was looked at, leaves the ingredient's other offers on that review, and the Notice says what was added and that it stays unconfirmed until checked (amended 2026-11-04).
  - **Changing an ingredient** in the picker writes a spelling for every recipe using that name. The row and the totals update without a reload and the Notice reads "Resolved 'minced garlic' as garlic in 3 recipes." A name another ingredient already has shows at the row: "'scallion' is already a spelling of green onion. Use green onion · Choose another"; nothing is written until one is pressed.
  - **Pins:** a quiet "Pin product…" on a resolved line opens a product typeahead that offers only products of the line's ingredient; a pinned line shows the product with "Pinned · Unpin". A refused pin shows its reason at the row.
  - **Moving a name:** a quiet "Resolve to another ingredient…" under it opens a panel across the row: "‘lemon juice’ means lemon. Moving it changes 34 lines in 9 recipes: …", up to five titles and "and 4 more", any plurals and pins it affects, then the ingredient picker "Move it to". Nothing moves until "Move to lemon juice" is pressed; the Notice reads "Moved 'lemon juice' to lemon juice: 34 lines in 9 recipes." and focus returns to the row's button. An ingredient's own name can't move, and the panel says so (issue 524).
  - **Keyboard:** every picker is a combobox; Enter chooses; after a choice focus moves to the next line that needs one, so a recipe can be resolved and pinned top to bottom. The shortcuts are listed under the table, as on receipt review.
- **Cost history:** under the table, the committed snapshots for the current basis as a line chart by date, series from the chart palette, with provisional points drawn hollow and labelled "provisional". It hides with fewer than two points (D22).
- **States:**
  - Parse error: a squash alert under the header, "This file can't be read: {message}." (the message carries the line and column; package 8, 2026-10-10). The last good cost table stays beneath it, headed "Showing the last version that could be read."
  - Missing: a neutral alert, "This file is no longer in the repository. Its costs and pins are kept until you remove it." A relink proposal sits inside it: "Is it now '{title}' ({path})? · Relink · Not the same". "Not the same" posts to `POST /api/v1/recipes/{id}/relink/dismiss`, which clears the proposal and remembers the file's path, so no later scan proposes it for this recipe again (package 8, 2026-10-10). "Remove recipe" confirms in an inline tomato panel, like Remove purchase, with focus on Cancel; afterwards the list opens with the Notice "Removed {title}."
  - Uncommitted: the "Uncommitted" badge in the header and "Provisional" on the totals.
  - Not costed yet: "Costing…" on the totals strip; a recipe with no priced line shows "—" totals and the row words say why.
  - Error: a tomato alert; never an empty page.

**Resolve recipe names** (`/cook/recipes/resolve`; reached from the inbox and the list's waiting line; no nav item).

- **Header:** "Resolve recipe names", with the description "Say once which ingredient each name means. It's remembered for every recipe." A count strip below reads "14 names · in 9 recipes".
- Under the count, while any name's standard-list proposal is exact (the entry's own name, its plural or a listed spelling, `exact: true`), "Accept the 12 exact matches" (primary) with the hint "Names that are a standard ingredient's own name, plural or spelling." `POST /api/v1/recipes/resolve/exact` resolves them together, two names for one entry sharing one new ingredient, and answers `{resolved, remaining}`; the Notice says "Resolved 12 names by the standard list. 5 left." A name with an exact entry carries that one proposal, without similar or USDA guesses (amended 2026-11-12).
- **Rows,** most-used first, divided lines as on the link page. Each shows the name as written (and its normalized form when it differs, in a caption), "in 3 recipes" with the titles as links (two, then "+1 more"), and then its proposals as soft buttons, up to three, each with a neutral badge naming its tier: "standard list", "without 'minced'", "USDA", "model". A model's guess carries a squash outline, as on product review. After them: the ingredient picker labelled "Choose an ingredient" (standard names allowed, which creates one on choice), and "Not an ingredient".
- One decision applies to every recipe using the name and writes one spelling. The row leaves, focus moves to the next row's first proposal or its picker, and a polite live region says "Resolved 'minced garlic' as garlic in 3 recipes. 13 left." (DV12).
- "Not an ingredient" records the name as ignored; the live region says "Ignored 'parchment paper'. It won't be asked about again."
- A collision shows inside the row: "'scallion' is already a spelling of green onion. Use green onion · Choose another". "Use green onion" confirms that spelling.
- A failed decision shows an Alert inside its row and keeps the input.
- **Keyboard:** Tab reaches each row's proposals in order, Enter chooses the focused one, and the picker is a combobox; nothing needs a pointer.
- **Finish:** an olive Notice, "14 resolved: 11 matched, 2 created, 1 ignored.", then "Every recipe name is resolved" with Back to Recipes.
- **States:** "Loading…"; an error alert with Try again.

**"Used in" card on the ingredient hub** (built with 3E; `07` criterion 33). In the right column under Products: the recipes whose lines resolve to this ingredient (`GET /api/v1/ingredients/{id}/recipes`), each a link with the line's quantity as written, up to ten, then "All {n} recipes", which shows the rest in the card (the recipes list has no ingredient filter; package 8, 2026-10-10). An ingredient used in no recipe has no card.

**Inbox row.** Badge "Recipe", title "14 recipe names to resolve", detail "In 9 recipes", action Resolve. One row however many names wait (G6).

**Phone, below 1024px.**

- The list's rows stack: title and badges, the path caption, then cost and known on one line; the controls scroll sideways as chips.
- The recipe page is one column: the totals strip and basis control first, then the cost table, then the rendered recipe, with "Jump to recipe" in the header.
- At 390px each cost-table line is a block: the text as written, the ingredient or its picker, quantity and price on one line, and the cost right-aligned. The table never scrolls sideways (`07` criterion 32). Pickers and "Pin product…" are 44px.
- Resolve rows stack the name line, the recipes line, then proposals and "Not an ingredient" as a row of 44px buttons; the count strip stays pinned under the header (DV11).

## Plan: lists and trips (Plan: list · Plan: trips · Plan: trip · Plan: at the store)

Written at the Phase 4 review (2026-10-12) for `17`. Plan is the household's weekly loop between Cook and Shop: a shared list per kitchen (4A), a trip planned from it (4B), and the stops of a chosen plan worked through in the aisle (4C). Every page here is kitchen-scoped and carries the kitchen's name as a neutral tag; nothing else in the app does. Nothing in Plan is blue except actions; stale and estimated marks are squash; the cheapest variant's figures are not coloured. Each block is marked with the sub-phase that builds it.

**The kitchen switcher (4A; Phase 4 review, 2026-10-12, L3 and L7).**

- **Sidebar:** in the footer, above the signed-in user: a neutral chip reading the current kitchen's name with a small chevron. It is a menu button; the menu lists every kitchen with a check beside the current one, and choosing one writes the server setting and refetches the scoped panels on screen. It is shown only with two or more kitchens; with one, nothing is there and no page carries a tag.
- **More sheet (phone):** the same chip as the first row of the More sheet, full width at 44px, with the kitchens as a radio list that opens in place. The List tab's header names the kitchen, so the current one is visible without opening More.
- **Palette:** "Switch to {kitchen}" for each other kitchen in the Actions group, section "Plan".
- **The tag:** a neutral pill naming the kitchen, placed after a page or panel title; on the list page, the Home panel, the trips list and the trip page. Household-wide pages (Purchases, Compare without its filter, the catalog) never show one.
- **Compare prices** (now `/plan/compare`; `/shop/compare` and `/compare` redirect with their parameters): the header gains "Kitchen: All · {name}" as a segmented control, All by default and kept in the URL (`?home_base_id=`); with a kitchen chosen, only prices at that kitchen's locations are shown and the tag appears. The recipe page's cost table gains the same control beside its basis control, computed on demand and never snapshotted.

**Shopping list** (`/plan/list`; 4A).

- **Header:** "{Kitchen} list" as the h1 (the kitchen tag is the title itself here), the description "What this kitchen needs next. Anyone can add, claim and check." and the primary action "Add item", which puts focus in the inline add row rather than opening a drawer, since adding is the page's whole work. Secondary: "Add from recipe" (a drawer) and "Start a fresh list".
- **Inline add:** a row at the top of the unchecked group: the 1G ingredient picker labelled "What do you need?"; the picker matches ingredients only, and "Use product…" switches it to the product typeahead (name, brand and barcode), which adds a product item (package 4, 2026-10-12); an optional amount and unit (the unit select offers the ingredient's dimension first); "Add". Enter adds and keeps focus in the picker, so a list can be typed through. Chips under the picker: "Deferrable" and "Minimum quality" (stars; ingredient items only), both off by default; a note field opens from "Add a note".
- **Items, in two groups:** "To get ({n})" then "Checked ({n})", divided lines, never cards. A row shows: a 28px check circle at the left with a 44px hit area; the name (the ingredient, or the product with its pack in a caption; the brief carries no brand (package 4, 2026-10-12)); the amounts as written, each (amount, unit) pair in its own figure ("2 lb · 1 bunch"), shown per lb, oz or fl oz as the unit-display rule says, never summed across units that do not convert; a "deferrable" caption and the minimum quality as walnut stars when set; "from recipe" as a caption linking to the recipe on recipe items (the item carries `recipe_id` only (package 4, 2026-10-12)); a claim chip; and the note, where an item from a recipe names the alternatives its line allows and for how much, "or fern milk for 0.5 cup" (issue 434). Unchecked items are oldest first; checked items newest first, with who checked them and when in a caption, and "Uncheck".
  - **Claim chip:** a neutral pill, "{name} is getting it", on a claimed row; "I'll get it" is a quiet secondary action on an unclaimed row, and the claimant sees "Unclaim". Anyone may check a claimed item; the check clears the chip (L2).
  - **Check:** the circle ticks, the row moves to the Checked group, and a polite live region says "Checked {item}. {n} to get." The page refetches every 15 seconds while visible, so two phones see each other's checks; a mutation that answers `409 stale_item` puts the server's row in place and says "Updated by someone else; showing the latest." (the 409 carries the row, not the editor (package 4, 2026-10-12)).
  - **Edit:** a row's name opens an inline editor for amounts, note, deferrable and minimum quality, with Save and Cancel; Delete (tomato text) asks inline for an item that was claimed by someone else.
- **"Add from recipe" drawer:** a recipe typeahead, a Scale field (default the recipe's servings, as "4 servings · ×1"), then "Add to list" as the footer action, after which the Notice reports "{n} added, {k} merged into items already on the list, {u} unmapped lines skipped · Resolve them" (there is no dry-run preview before writing (package 4, 2026-10-12)). Lines whose quantities cannot combine appear as separate (amount, unit) pairs. the drawer follows the unsaved-input rule once a recipe is chosen. The Notice afterwards reads "Added {n} items from {recipe}." Adding the same recipe again merges and says so.
- **"Start a fresh list":** confirms inline under the header, never in a dialog: "Archive this list and start a new one? {n} unchecked items carry over." with a "Carry unchecked items over" checkbox (on) and the buttons "Start a fresh list" and Cancel, focus on Cancel. Afterwards the new list opens with the Notice "Started a fresh list · Open the old one". The archived list is read-only at `/plan/list?list_id=`, headed "{Kitchen} list · archived {date}" with a neutral "Archived" badge and "Back to the current list"; the carried items are not marked on the archived list, since the link lives on the new item (`carried_from_item_id`, L8 (package 4, 2026-10-12)).
- **States (G11):** empty: "Nothing on the list. Add what you need, or add a recipe's ingredients." with the add row focused; an archived list that was empty says so; error: a tomato alert "Couldn't load the list" with Try again, never the empty state; loading: skeleton rows.

**Home list panel** (4A; desktop only, L5). In Home's right column above Recent purchases, a card headed "{Kitchen} list" with the unchecked count in its title ("{Kitchen} list · 7 to get"): the five oldest unchecked items with their amounts and claim chips, a one-field inline add (the ingredient picker and Add; Enter adds), and "Open list" as the card's one action. A kitchen with nothing to get reads "Nothing on the list" with the add field. The panel is not on the phone Home.

**"Add to list" on an ingredient, a product and a recipe** (4A; the product page added 2026-12-29, #555: a secondary action, for an active product, opening the same panel as an ingredient without the minimum quality, and adding that product). The ingredient hub's header gains "Add to list" as a secondary action (no longer dormant): it opens a small inline panel under the header with amount, unit and "Deferrable", and "Add" confirms through the Notice "Added {ingredient} to the {kitchen} list · Open list". The recipe page's header gains "Add to list" with the same panel plus the Scale field; the Notice reports the counts afterwards, as the drawer does (package 4, 2026-10-12). Both name the current kitchen in the panel, so a person at the wrong kitchen sees it before adding.

**Trips** (`/plan/trips`; 4B).

- **Header:** "Trips", with the description "Where to shop for the list, in what order, and what the alternatives cost." Primary "Plan a trip" opens the inputs in a right-side drawer.
- **Drawer, "Plan a trip":** Starting from (a place select, default the kitchen), Ending at (default the start), When (date and time, default the next hour), Value of your time (per hour, pre-filled from the household setting with the hint "What an hour of driving and shopping is worth to you"), Stops at most (1–4, default 3), and a collapsed "More": mileage rate and minutes per stop. Footer: Cancel and "Plan". The drawer follows the unsaved-input rule. An empty list refuses with "Nothing on the list to plan for" and a link to it.
- **List:** rows newest first: the planned time, the status badge (Planned neutral, Underway neutral, Done olive, Abandoned neutral), the chosen variant's stores in order or "Not chosen yet", its cost and minutes, and after a trip "predicted ${x} · actual ${y}". Each row opens the trip page.
- **States:** empty: "No trips yet. Plan one from the {kitchen} list." with Plan a trip; error: a tomato alert with Try again.

**Trip page** (`/plan/trips/:id`; 4B, with 4C's actuals).

- **Breadcrumb:** Plan / Trips. **Header:** "Trip, {planned time}" with the status badge and the kitchen tag; a meta line of the start and end places, the value of time and the stop limit. Primary: "Choose" lives on the variant cards until one is chosen; afterwards the primary is "Replan", which makes a new plan from the same inputs and the list as it is now (P1), and "Abandon" is a quiet tomato-text secondary that confirms inline. As built, once a plan is chosen the primary is "Start the trip" (or "Continue at stop {n}" after a stop is done), going to the first stop not yet done, with Replan secondary; Replan is primary again once every stop is done (Phase 4 build, 2026-10-13).
- **Three variant cards side by side** (stacked below 1024px), headed Fastest, Cheapest and Balanced, each with: item cost, driving and shopping minutes, mileage when a rate was given, and the total; the marginal trade against Balanced stated in both currencies, "$3.20 more, 14 minutes less" or "the same as Balanced"; the stores in order with their subtotals; and a "Choose" button. "estimated" in squash on a card with any estimated leg, with the hint "Drive times are estimates: the routing engine wasn't available." Once chosen, the other two cards fold to their headline figures behind "Show the other plans" and the chosen card reads "Chosen {time}". The Cheapest card's heading carries an olive "cheapest" badge with its word, as olive marks the cheapest price elsewhere; the figures themselves are tabular and never coloured.
- **Stops:** for the chosen variant (or Balanced until one is chosen), each stop as a section: "Stop {seq} · {store}", the leg before it ("{n} min · {km} km · arrive {time}", "estimated" in squash where the leg was), the overhead minutes, each item with its product, packs and line cost ("stale" in squash on an old price), the subtotal, "Navigate" (opens the phone's maps application in a new tab) and, once chosen, "Open this stop" to the at-the-store screen. After a stop is done: "Done {time} · predicted ${x} · actual ${y}" and a link to the purchase; the header's meta line sums predicted beside actual for the whole trip.
- **Annotations:** under the cards, a neutral list, one sentence each with its item or store named: a forced stop ("Only {store} sells {product}"), a defer suggestion ("Leaving {item} for next time saves $4.10 and 22 minutes"), a stale dependence ("$12 of Cheapest rests on prices older than 90 days; it's still cheapest without them" or "…and wouldn't be"), an unsourceable item ("No store near {kitchen} has a price for {item}" with the reason), unknown hours, a store left out for its hours, and estimated legs. Stale, estimated and unsourceable sentences carry a squash mark and their words; nothing is colour alone.
- **Map:** the vendors map component (`MapView`, T9) with the kitchen pin, numbered walnut stop pins and straight segments between them in order; the selected stop's pin is herb. It is a picture of the plan, not a route.
- **States:** "Planning…" with skeleton cards while variants compute; a plan whose list emptied before choosing says so; a 409 on a second Choose refreshes into the chosen view; error: a tomato alert with Try again.

**At the store** (`/plan/trips/:id/stop/:seq`; 4C). Laid out under Phone below, since it is a phone screen first; on desktop it renders in one centred column of the same layout.

**Phone, below 1024px.**

- The List tab opens `/plan/list` with the kitchen's name in its header (L7); the add row sits under the header and the picker opens the keyboard; rows stack the name line, then amounts and chips, with the 28px circle at the left and "I'll get it" as a 44px button; the Checked group is folded with its count. "Add from recipe" is a full-screen sheet; "Start a fresh list" is under a "More actions" sheet with the archived lists.
- Trips rows stack the time and status, then the stores line, then the figures. The Plan drawer is a full-screen sheet with 44px fields.
- The trip page stacks the three cards, Balanced first, each full width with its "Choose" at 44px; the stops follow; the map comes last at a fixed height; at 390px nothing scrolls sideways (`17` criterion 20).
- Every Plan control is at least 44px with a visible focus ring and 4.5:1 contrast in both themes.

## Ingredient hub (Ingredient hub)

The most important detail page; search results and inbox items land here most often.

- **Breadcrumb:** Catalog / Ingredients.
- **Header:** the ingredient name with its category chip, and a meta line of canonical unit and perishability. "Inventory tier" is omitted until Phase 5 (T16). "Log shelf price" is the primary action; "Add to list" is a secondary action once Plan is built (Phase 4 review, 2026-10-12; laid out under Plan), and omitted before.
- **Summary strip:**
  - **Best recent price:** the lowest normalized unit price in the last 90 days, shown per lb, oz or fl oz as 08 describes, with product, vendor and date, on an olive-tinted card, because olive marks the cheapest price. Prices that can't be compared are excluded (G8).
  - **Last 90 days:** a sparkline and the min–max range across vendors, from `GET /api/v1/ingredients/{id}/price-history?days=90` (D22). The sparkline hides with fewer than two points.
  - **Stock:** dormant until Phase 5. It is omitted, not shown empty.
- **Prices by vendor** (left, wider):
  - Columns: the vendor with its pricing scope in plain words ("Same price at every location" or "Price set per location", T15), the product, the normalized unit price, and the date seen.
  - Sorted by unit price.
  - Prices that can't be compared yet sort last. They show the pack price and "Can't compare yet · add density", which links to the bridge editor (G8).
  - A link to Compare prices.
- **Made from** (issue 524; right column, under "Made by recipe", shown with Cook): "Say what it's made from" opens a small form in place: the ingredient, "1 lime gives" with an amount and a unit, and Save. Set, it reads "lime · 1 lime gives 30 ml" with a squash "estimate" badge until Confirm, then Change and Remove. The Notice says how many recipes were recomputed.
- **A kind of** (issue 525; right column, under "Made from", shown with Cook): "Say what it's a kind of" opens an ingredient picker in place. Set, it links the parent, says when recipes naming the parent use this ingredient's prices, and offers Change and Remove. An ingredient that has kinds lists them under "Kinds of whiskey" instead, with no button, since there is one level.
- **Right column:** Products as pill links, then the "Used in" recipes card once Cook is built (Phase 3 review, 2026-10-09; laid out under Cook above). With no recipe using the ingredient the card is omitted, not shown empty.
- **Empty:** "No prices yet" with Log shelf price.
- **Merge and link (#211):** the header's secondary actions are "Merge into…", "Link to standard name" (only while the ingredient isn't linked) and Deactivate or Activate; below 1024px they share one "More actions" sheet, as on the product page. Edit details and Log shelf price stay in the header.
  - "Merge into…" opens a card under the header with an ingredient picker labelled "Merge into", catalog only. Choosing the ingredient itself says "Choose another ingredient. This is the one you're on." Choosing another opens the link page's merge panel, with the other ingredient kept by default under its own name.
  - "Link to standard name" opens the link page's standard-list search; choosing a name links it, with the Notice "Linked {name} to {standard name}.", or opens the merge panel when another ingredient already has that name.
  - After a merge that kept the other ingredient, the Notice reads "Merged into {name}." with "Open {name}", which takes focus. After one that kept this ingredient: "Merged {other} into {name}."
  - A merged ingredient's page starts with an info alert, "Merged into {name}. Its products and spellings are there now.", linking the survivor, and offers no merge, link or reactivation.

## Ingredient vocabulary (1G)

Sub-phase 1G (`03`) adds the ingredient picker's spellings and standard names, a link page, and USDA suggestions on Needs a bridge. Decision IDs in this section (DV1–DV25) refer to the 2026-09-30 design review.

**Words (DV16).** The list is "the standard list"; one entry is a "standard name". Row actions are Link, Rename, Merge (only when needed) and Skip; states are To review, Linked, Merged and Skipped. "Confirm" stays reserved for bridges. Ingredient names are lowercase, except proper nouns.

**Ingredient picker (DV9, DV22–DV24).**

- Rows, in order: an exact name or spelling match, other catalog matches, a "From the standard list" group, then "Create new ingredient “…”".
  - A spelling match shows "matches green onion" and is read aloud as "green onion, another name for scallion".
  - One row per ingredient, however many of its spellings match.
  - Standard names carry their category chip; nothing in the group is blue except the focus ring.
  - The group heading is announced by screen readers.
- "Create new" is hidden when the typed text equals any name, spelling or standard name (DV23).
- Standard names appear only where the picker can create an ingredient, and not when editing a product. Compare and Map never show them.
- Choosing a standard name creates nothing until the form saves (DV22). After a choice, the field shows "scallion · g" with the hint "matched green onion", or "New, from the standard list" (DV24). A `409` or `422` shows at the field.

**Link page** (`/catalog/ingredients/link`; no nav item; DV1, DV3–DV5, DV10–DV17, DV25).

- Header: "Link ingredients to the standard list", with the description "Give each ingredient its standard name so spellings and USDA data line up." A count strip below reads "13 to review · 4 skipped".
- When two or more rows suggest the standard name the ingredient already has, with no merge needed, the list opens with "Link the 3 that match exactly" (secondary) and the hint "Each already has its standard name." It links them one after another; the Notice says "Linked 3 ingredients to the standard names they already have." (amended 2026-11-12).
- Rows, likely duplicates first. Each row shows the ingredient's name, canonical unit and product count; the suggested standard name ("→ scallion"), or "No standard name fits"; the USDA food it would link to; and the actions Link, Rename… and Skip. "Choose another standard name" opens a search of the standard list only (DV4).
- Rename is an inline field with Save and Cancel. A name another ingredient has shows "scallion already exists · Merge into it" (DV13).
- **Merge (DV10, DV15)** appears only when Link or Rename hits a name another active ingredient has. It opens an inline tomato-tinted panel, like Remove purchase:
  - "Merge green onions into scallion? 3 products move. green onions becomes another spelling."
  - When units differ: "Units differ (each → g): 4 prices will need a weight per bunch."
  - "Keep:" radios for the two ingredients with their product counts, defaulting to the one with more products.
  - Tickable measures to copy, pre-ticked when their units share a dimension.
  - "This can't be undone here." then tomato-text "Merge" and Cancel. Focus starts on Cancel.
- A decided row leaves. Focus moves to the next row's Link, or its search when it has no suggestion, and a polite live region says "Linked green onions to scallion. 12 left." (DV12). Skipped rows fold under "Skipped (4)", each with Reopen (DV3).
- Finish (DV5): an olive Notice, "21 reviewed: 14 linked, 3 merged, 4 skipped.", with "Next: review USDA densities for 9 ingredients" when there are any.
- States (DV17, DV25):
  - Loading: "Loading…".
  - Empty: "Every ingredient is linked or skipped" with Back to Home.
  - A failed action shows an Alert inside its row and keeps the input.
  - With no USDA data, rows omit the USDA line.
- While any ingredients are skipped, the Ingredients list shows "4 ingredients skipped when linking · Review" (DV14).
- Phone, below 1024px (DV11): each row stacks the name line, the "→ scallion" line with the USDA food, then Link, Rename and Skip as a row of 44px buttons. The count strip stays pinned under the header.

**USDA suggestions on Needs a bridge (DV2, DV6–DV8, DV18–DV21).**

- A first section, "USDA suggestions", sits above the existing table on Needs a bridge. There is no separate page.
- Grouped rows, never cards (DV8). Each group shows:
  - the ingredient, its unit and the USDA food it is linked to;
  - the densities as radios, each with its portion, grams and the resulting g/ml to three significant figures. The suggested one (the cup, else the largest portion) starts chosen, and "These portions differ by N%. Check a label before confirming." shows when they differ by more than 5%;
  - the measures as checkboxes, ticked when the label is one a receipt or recipe would name, unticked otherwise ("nlea serving", "strip medium");
  - "Wrong food? Change the link", which opens a search of the loaded USDA foods in the row, with "Use this" on each, "No USDA food" and Cancel;
  - "Accept selected" and Skip.
- The list shows 20 groups at first, under a count ("182 ingredients with values to review · showing 20"), with "Show 20 more (N not shown)" (amended 2026-11-12).
- A footer names the source: "Data: USDA FoodData Central, release 2026-04-30".
- There is no accept-all (DV18). A decided ingredient leaves the section.
- Values the ingredient already has are not offered (DV19). An ingredient counted in `each` gets measures only (DV21).
- A race shows "scallion now has a density of 0.52 g/ml (unconfirmed). Keep it · Replace", with Keep it first (DV19).
- After accepting (DV20): the Notice "Saved 3 values for scallion, checked. · Open scallion". Choosing values on this review is the check, so they are stored confirmed and do not wait again under Unconfirmed values (amended 2026-11-12).
- With no USDA data loaded, the section says "USDA data isn't loaded yet. Whoever runs this Kitchen ERP can load it with kerp import usda." and no inbox row appears (DV6).

**Setting packs on Needs a bridge (#186).**

- Above the table, a count line: "71 products · 64 need a pack size". It drops as packs are set.
- Products worth doing come first, most used first, each saying why: "in 4 recipes · bought on 6 days in the last year" (04, #592). The rest follow under "Others (123)" with "In no recipe, and bought on one day or none in the last year. Home doesn't count these." With none worth doing, the first group reads "Nothing left that a recipe uses or that you buy often."
- **On a receipt's review (#592)**, the current line whose product has no pack, is priced by count, and whose ingredient is measured in g or ml offers "Add the pack size" (ghost). It opens the same editor in place, "Pack saved." replaces it, and prices are worked out again as on this page. It is never asked for and never blocks a commit.
- The "Prices waiting" column counts the product's prices that can't compare yet; when some of its other prices already do, it reads "3 of 12" (`price_count` on `GET /api/v1/price-book/needs-bridge`; amended 2026-11-12).
- A row missing a pack offers "Set the pack" (secondary). It opens an editor in a full-width row under the line, with Pack quantity, Pack unit and, for a mass or volume unit, "Pieces (optional)". Save pack is primary; Cancel and Escape close it.
- Saving uses the ordinary product update, which re-prices the product. The Notice says "Saved the pack for Bread Flour.", and the editor for the next product waiting on a pack opens with focus on its quantity, so a batch can be worked through from the keyboard.
- A product whose prices now compare leaves the list. One that now needs something else, such as a density, stays with its new reason.
- Rows missing a density or a measure keep their link to the ingredient page.
- A row whose pack is counted in pieces for an ingredient measured in g or ml reads "pack has no weight" and offers "Weigh one" (secondary) above "Set the pack" (issue 357). It opens a form under the row: "One limes weighs (g)", hinted "Weigh one, or read it from a label.", with Save and Cancel. Saving adds the ingredient's "each" measure, measured and confirmed. The Notice says "Saved what one limes weighs. Its packs in pieces are priced through it.", and every pack of N pieces under the ingredient is priced through it.
- A row priced per bunch with no "bunch" measure reads "bunch not weighed" and offers "Weigh one bunch" (secondary, #371) instead of Set the pack. Its form reads "One bunch of cilantro weighs (g)", hinted "Weigh one bunch, or read it from a label."; saving adds the ingredient's "bunch" measure, measured and confirmed. The Notice says "Saved what a bunch of cilantro weighs. Its bunches are priced through it.", and every bunch of the ingredient then compares by weight. Until then its prices show "$1.29 a bunch" in Prices by vendor, with "Weigh one bunch to compare" under them, linking here.
- A "no density" row whose ingredient is in g, and whose every product with a pack is sold by volume, also offers "Measure in ml instead" (secondary, issue 358). It opens a panel under the row. The panel says the prices will be worked out per ml, lists the measures in g that will be removed, and names the recipes that use the ingredient, whose weights will then need a density. "Switch to ml" makes the change. The Notice says "Tarn apple juice is measured in ml now.", and every row for that ingredient leaves the list.
- Checks run before saving: "Pack quantity must be a positive number, like 500.", "Choose a pack unit.", and "Pieces must be a whole number, like 5."
- Phone, below 1024px: the editor stays in view while the table scrolls sideways, its fields stack, and its buttons are 44px.

**Unconfirmed values on Needs a bridge (issue 356).**

- A last section, "Unconfirmed values" (`#unconfirmed`), lists every density, named measure and product density saved as unconfirmed, from `GET /api/v1/bridges/unconfirmed`. It is hidden when there are none.
- A line under the heading: "12 values were saved without a check. Confirm each one against a label, or fix it. 2 look wrong and are listed first."
- Each row shows the ingredient (a link to its page), what the value is ("Density", "Measure", "Density of Tarn clover honey"), the value ("1 cup = 125 g", "1.42 g/ml"), the density a volume measure implies, and its source in words ("from USDA", "from a label").
- A value no food could have (the same check as the ingredient page's measure warning: 0.05 to 2.5 g/ml, or within 25% of a mass unit) comes first, with the reason under it.
- Confirm (primary), Edit and Delete act in place. Edit opens a field under the row whose Save and confirm saves the value as read from a label and confirms it in one step. Each action names its value for screen readers, and the list refreshes without a reload.
- 20 rows at first, with "Show 20 more (N not shown)" (amended 2026-11-12).
- The first row of an ingredient with two or more plausible density and measure values carries "Confirm all 4 for honey" (secondary): `POST /api/v1/ingredients/{id}/bridges/confirm` confirms them together and answers `{confirmed}`. A value that looks wrong, and a product's density, are never confirmed in a batch (amended 2026-11-12).

**Inbox rows (DV1, DV7).**

- Badge "Link", title "13 ingredients to link to the standard list", action "Review", while any ingredient is To review.
- Badge "Bridge", title "12 bridge values wait for a check", action "Check", linking to `#unconfirmed` (issue 356). It counts without reading the values.
- Badge "USDA", title "9 ingredients have USDA densities to review", linking to the section above. It appears once no ingredient is To review, or when a linked ingredient has suggestions. The link page's finish Notice points to it.

## Products (Products: search and catalog first · Products: add drawer · Add drawer: unsaved input)

- **Header:** "Add product" is the primary action.
- **Search:** a 48px field matching name, brand, ingredient or barcode. It searches on the server (`GET /api/v1/products?q=`, D12).
- **Filters:** "All" plus category filter chips in category colours, filtered on the server by `category_key` (D12), and, at the right, a "Needs a photo" checkbox (products with no main photo, `no_photo=true`, #184) and a "Show inactive" checkbox.
- **Table card:**
  - Columns: Product (a 40px photo or placeholder, then name over brand; PD5), Ingredient (name, then a chip naming its group as the filter chips do, with the ingredient's own category word beside it when it differs, "Pantry · Dry goods"; issue 247), Pack, Quality, and Last paid (price over vendor and date).
  - Quality shows walnut stars with an accessible label (T13b), or "—" when unrated.
  - Rows are ordered by name.
  - Last paid comes from committed purchases (T16).
- **States (G11):** a filtered-empty list reads "No products match 'oat' in Dairy · Clear filters"; the No category filter alone with nothing in it reads "Every product has a category"; a truly empty list reads "Add your first product".

**Add product drawer.**

- **Fields, in order:**
  - Start from a web address (optional, PD20). Name and item number taken from the address carry the hint "From the address", and a pasted address counts as typed input for the discard rule. With the products helper set up, the Notice after saving reads "Added {name}. Details from the page will arrive in Needs you"; without it, the field says "This page can't be read from here. Use Save to Kitchen ERP on the page."
  - Ingredient: search, with the hint "no match creates a new ingredient".
  - Brand and Name, side by side.
  - Pack size: quantity plus unit.
  - Barcode (optional).
  - Quality: None plus five star toggle buttons.
  - Notes.
  - A collapsed "Density override" section.
- **Footer:** Cancel and "Add product".
- **Density:** when the chosen pack unit can't convert to the ingredient's canonical unit, the density section expands and says why. Saving without a density is still allowed; a Bridge inbox item appears once a price is observed for the product (T7).
- **Unsaved input:** the drawer follows 08's rule (D5).
- **After saving:**
  - If the new row is visible, it takes focus.
  - Otherwise the Notice reads "Added {name} · Open it", with focus on the link (G10).

**Product page: photos and labels (PD4, PD16).**

- A Photos card sits right after the meta line. It shows the main photo at 480px (its cutout on the card surface when it has one) and the other photos as thumbnails.
  - Per photo: "Use as main photo" and "Hide". "Show hidden (n)" brings hidden photos back, like "Show voided".
  - "Cutout | Original" is a segmented control, shown only when a cutout exists.
  - "Add photo" (secondary) uploads up to four photos with a role each.
  - Attribution, when a source requires it, is a caption under the photo.
- **Photo states:**
  - A photo being prepared is a neutral tile reading "Preparing photo…".
  - A photo that failed reads "Couldn't process this photo · Retry".
  - No photo at all shows the category placeholder (08) beside "Add photo".
- A Labels card follows, one row per label photo (Front label, Nutrition, Ingredients, Shelf tag) with its read text beneath.
- In Price records, a posted price reads "Posted online, not counted in cheapest".

**Product page: merging a duplicate (#179).**

- The header's secondary actions are "Merge into…" and Deactivate (or Activate); below 1024px they share one "More actions" sheet, as on Vendors.
- "Merge into…" opens a card under the meta line: a product typeahead labelled "Product to keep". Choosing the product itself says "Choose another product to keep."
- Choosing another product opens a tomato confirmation panel, as the ingredient merge's: "Merge {this} into {kept}?", what goes there ("3 prices, 1 code and 1 receipt wording go to {kept}."), any unit warnings in a squash box (the packs' units differ; prices that wait on a density), "This can't be undone here.", then Merge (danger) and Cancel, with focus on Cancel. "Choose another product" goes back to the typeahead.
- After the merge the Notice reads "Merged into {kept}." with "Open {kept}", and the page shows the merged state.
- **Merged product:** a neutral notice under the header, "Merged into {kept}. Its prices, codes, photos and receipt wordings are there now.", linking to the kept product. The header has no actions.

**Product page: codes (#448).**

- A "Codes" card sits after Category, shown only when the product has a code: "Receipt lines and scans that print one of these are identified as this product." Each row reads "{code} · {kind}", then " at {store}" for a store's code and " · remembered from a receipt" when a receipt taught it ("12345 · Weighed-item code at Tideline Market · remembered from a receipt"). The kinds are Barcode, PLU, Item number and Weighed-item code.
- The barcode row reads "Changed in Edit product". Every other row has "Forget" (secondary), which opens a tomato panel under the row: "Forget {code} ({kind})?", "Lines it already identified keep this product. New lines that print it wait to be identified.", then Forget (danger) and Cancel, with focus on Cancel. Cancel returns focus to the row's Forget. After forgetting, the row leaves, focus moves to the card's heading, and a status line reads "Forgot {code}."; when that was the last code, the card stays and reads "This product has no codes now."
- A merged product shows no Codes card; its codes are the kept product's.

**Product page: price records (#73).**

- A "Price records" card sits under the prices chart and lists every current price for the product: amount per quantity, location, date, and whether it was a shelf price or came from a purchase.
- **Shelf price:** a "Void" action (tomato, secondary weight) opens an inline form under the row. A reason is required ("Why is it wrong?") and is kept with the voided price. Confirming voids it; it leaves the chart, cheapest and compare, and the original stays for audit.
- **Price from a purchase:** no Void. The row links to "Correct in its purchase", because voiding it on its own would leave the purchase saying the line was observed.
- **Show voided:** a checkbox at the card's right brings back voided prices, struck through, with "Voided: {reason}" and no actions.

**Ingredients** follows the same pattern as Products: search and catalog first, "Add ingredient" in a drawer, and a category field that suggests the nine known categories.

## Product review (2L; PD1, PD2, PD6, PD10, PD13, PD18)

Reached from the inbox at `/catalog/products/review/:id`; no nav item. Laid out like receipt review.

- **Left, sticky:** the evidence. This is the main photo or cutout, then the source address as plain text and the capture's channel and date.
- **Right, one surface, sections divided by space and Fraunces headings (no stacked cards):**
  - **Header:** h1 "New product: {title}" or "Update {product}", with the meta line "From {vendor} · {how it arrived} · {date}".
  - **Match:** neutral radio rows, "Update {product}" (preselected on a strong match) or "Create new product".
  - **Summary:** name, brand, pack and barcode on one line. A field with alternatives or a conflict opens beneath it with its choices as radio rows, each with a neutral source badge; a model's guess carries a squash outline. Identity conflicts are squash, side by side, with no default. For a new produce product whose brand would not be kept (03, 1H, #694), a line beneath says so and why, with "Keep the brand"; the kind shown is then the one it will start with, unless the person picked one.
  - **Ingredient:** the ingredient picker (1G).
  - **Images:** photo tiles (08) as a radio group for the main photo, each with its size in pixels, a role select and a Hide checkbox.
    - On an update whose product has a main photo, that photo leads the group as a "Current" tile with "Keep as main photo". It stays preselected unless a photo with more pixels arrived, so a lower-resolution photo never replaces it by default. Keeping it holds it: if the main-photo rule (03) would pick an arrived photo instead, accepting pins the kept one, as "Use as main photo" does.
    - A photo with fewer pixels than the current main photo carries the squash pill "Smaller than the current main photo".
  - **Kind:** a segmented control: Branded, Store brand, Weighed, Loose, Market stall.
  - **Price:** shown when the capture had one. "Not one of your stores" is a squash outline with a location picker and defaults to recording no price.
- **Collapsed form:** with a strong match, no conflicts and an ingredient chosen, the page shows the summary with Accept and "Edit details".
- **Look this up online:** a secondary action, shown only when a products helper is set up (PD8).
  - After a click it reads "Asked the lookup helper 2 min ago".
  - Past the waiting threshold it turns squash: "No answer yet · Check System".
  - Answers carry the source badge "Lookup helper".
- **Sticky bar:** Reject (secondary) and Accept (primary). Accept stays disabled with its reason while something blocks it ("Choose an ingredient to accept").
- **A maker's own page** (04, 2M, #683): the header says "From Larkspur Foods, its maker". "Price and store" says what the maker sells it for and that it is never compared with stores' prices, with nothing to record, and asks "Where do you buy it? (optional)", filled with the receipt line's store when there is one. A similar product is offered as "Add these details to Stone-cut oats", above Create new product, with What's new showing what would change. A title from the page has the badge "Maker's page". The product's page links to it in a "From the maker" card, with the maker's price, the day it was saved and where you buy it.
- **Several sizes** (04, 2M, #683): a maker's page that lists several asks "Which size do you buy?" above Match, as radio buttons with each size's name, size and price, the page's own first ("The one on the page"), and "None of these" last. Until one is chosen the Summary has no size or barcode and Accept says "Choose which size you buy". A bundle asks "How many are in it?", filled with the number the page seems to say, and "Use this bundle" takes it. Choosing starts the rest of the review again with that size's details.
- **Above the bar, when the page shares no word with the lines it was clipped for** (04, 2D, #684): a squash-bordered box says what each says, with an unticked "Match these 2 lines at Juniper Market to it anyway". It never blocks Accept. The notice afterwards says what was matched, with "Undo the match", or that the lines still wait. The product's page keeps the offer in a "Matched from a clipped page" card, one row for each wording with its store, line count and Undo, until it is used.
- **After deciding:** while other proposals wait, the next oldest opens with the Notice "Added {name} · Open it"; after the last, the product's page. Reject has no confirmation dialog; its Notice reads "Rejected. The capture is kept."
- **States:**
  - **Still reading:** skeleton rows, "Reading this page…".
  - **Photo preparing:** a "Preparing photo…" tile; Accept stays available.
  - **Superseded or no longer pending:** an info Notice, "A newer capture replaced this · Open it", and the page is read-only.
  - **Decided earlier:** read-only, "Accepted Oct 1 · Open {product}".
  - **Barcode taken:** an inline squash panel by the barcode, "Barcode {code} already belongs to {product}", with "Update {product} instead" and "Keep reviewing".
  - **Accept failed:** a tomato Alert above the bar, choices kept.
  - **Nothing read:** "Nothing could be read from this photo. Fill in what you know.", with the fields empty and editable.
- **Keyboard:** Tab follows the sections; Match and the main photo move with the arrow keys; alternatives use the Combobox; Accept is Ctrl/Cmd+Enter or the button; focus starts on Match; the shortcut legend is receipt review's.

## Clip window (2M; PD9, PD21)

A small window, about 420×560, with no app chrome. h1 "Save this product".

- **Shows:**
  - the page title and address as text;
  - how many images came along;
  - the matched vendor, or "Not one of your vendors" with a vendor picker, "The maker's own page" and "Save without a store". The maker's page asks "Who makes it?", filled from the site's own name, and is remembered for the site (#683): the next page there says "From Larkspur Foods, its maker", with Change.
- **Actions:** primary Save, and Cancel.
- **States:**
  - "Waiting for the page…" until the page answers.
  - Signed out: a sign-in form inside the window, then the exchange repeats.
  - No page behind the window (the site cut the link): "This window isn't connected to a store page. Open the product's page and click Save to Kitchen ERP there, or paste its address in Add product."
  - The page never answers within 10 seconds: "The store page didn't answer. Reload it and click Save to Kitchen ERP again, or paste its address in Add product."
  - "This page is too large to save."
  - A failed save says what happened to the page and what to do next, ending "Try again, or paste the address in Add product." It never repeats a photo upload's wording: a page image that can't be used is skipped by the server, and an older server's refusal reads "Couldn't save this page: one of its images isn't a photo Kitchen ERP can use." A server failure reads "Couldn't save this page: something went wrong in Kitchen ERP."
  - "Already saved · Open it".
  - Success: "Saved · Review it in Needs you". The window stays open until closed.
  - A To identify card marked the lines it is for (04, 2D): a checkbox "Use for HC ROLLED OATS at Juniper Market (2 lines)", ticked when the page is that store's. When the page is already a product, a secondary "Use <product> for <wording>" identifies the lines at once and says "Matched 2 lines reading <wording> to <product>."
  - **The page is about something else** (04, 2D, #684): in place of that checkbox and Save, a squash-bordered box says "This page says Aged Gouda. The line says PICKLED BEETS.", with two equal secondary buttons, "Save for this line anyway" and "Save without the line".

## Settings: capture (2M; PD19)

`/settings/capture`.

- A draggable link styled as a secondary button, "Save to Kitchen ERP". It is not herb, because clicking it here does nothing.
- One sentence on dragging it to the bookmarks bar.
- The address it is tied to, with "Reinstall if this address changes".
- "Copy the code" for browsers that can't drag (iOS Safari).

## Vendors (Vendors · Vendors: map view)

- **Header:** secondary "Find nearby" and primary "Add vendor".
- **Controls:** a search field, a segmented control for kind (All, Chains, Independents, Markets, Stands), and a List/Map toggle kept in the URL (`?view=map`, T9).
- **List view:** a three-column grid of cards.
  - Each card shows the name in Fraunces, a kind pill, the number of locations, the last visit (from committed purchases, T16), and the pricing scope in plain words (T15).
- **Map view:**
  - Walnut pins that keep their kind shapes; the selected pin is herb (T13).
  - A shape legend, with the hint "Click the map to drop a pin".
  - The selected location's card at the top right.
  - All current map functions remain, including dropping a pin to create a vendor and its location.
- **Export and import (1F):** the header gains secondary "Export" and "Import" actions beside "Find nearby".
  - Export opens a small dialog with two sections, each offering YAML (first) and JSON. "Public — {s} of {n} locations shared" says what it holds and what it leaves out (notes, kitchens, store codes, stands, and locations neither shared nor linked), and when some are left out, "Link stores to OpenStreetMap or tick Share on a location to include more." "Household" says it holds everything, including store codes, notes and kitchens: "Keep it private." Below 1024px it sits behind "More actions" with Find nearby and Import.
  - Import opens a right-side drawer. Choosing a file runs a dry run ("Checking {file}…"), then shows the report top to bottom: the file name and whether it is a Public or Household file; a count strip, "{c} to create · {u} to update · {n} need you · {k} unchanged"; **Needs you**, where a conflict reads "Your edit is kept: {field} ({yours}). The file says {theirs}.", an unmatched row says why and what to do ("Matches 2 locations within 150 m; add a key or link it to OpenStreetMap. Not imported."), and each unknown kitchen reads "No kitchen called {name}"; **Will change**, created rows with their fields and updated rows as "{field}: {old} → {new}"; and "{k} unchanged" folded away. Rows are divided lines under these headings, never cards.
  - A refused file shows its reason inside the drawer and stays chosen, under "Choose another file". A file that changes nothing says "This file matches what you have. Nothing to import." and Import stays disabled. After Import, the Notice gives the counts, and says "{n} changed since the preview" when the run differed from it. The drawer follows the unsaved-input rule once a file is chosen; cancelling writes nothing.
  - Below 1024px, Find nearby, Export and Import sit behind one "More actions" button.
- **A vendor's online shop (13, 3.4):** the add and edit forms have an "Online shop" address under Website, with the hint "Where it sells online when that is another site, such as a storefront on a delivery service. Pages you clip there count as this store’s." A vendor that has one shows "online shop" beside "website" on its page.
- **Vendor suggestions (1F):** with suggestions waiting, a line above the list reads "{n} suggestions from {tool} to review · Review", and a vendor's page reads "{n} suggestions to review · Review". Both, and the inbox row (`/catalog/vendors?suggestions=1`), open one right-side review drawer; there is no review page.
  - The drawer shows one vendor at a time, chosen from a labelled picker ("{vendor} · {n}", largest first), with "From {tool} {version}. Nothing changes until you accept it." Rows sit under the vendor's name (its own facts) and then each location's name, as divided rows.
  - A row shows the field, the proposed value as the app shows it elsewhere (hours in words, pricing in words, an OSM link as "node 123"), what it replaces, the source's domain opening in a new tab (`rel="noopener noreferrer"`), and the tool's evidence as plain text under "Why". The tool's confidence is stored, not shown. Buttons: Accept and Reject, named with field and place ("Accept phone for Elm St").
  - A row whose field changed since it was proposed reads "Changed since proposed", then "Was {old} · Now {current} · Proposed {new}", with "Keep mine" as the main button and "Replace with proposed" beside it. "Accept all for {vendor}" skips such rows ("Changed rows are left for you.").
  - A decided row leaves; focus moves to the next row, and a polite live region says what happened. After a vendor's last row, the next vendor opens. Closing the drawer shows a Notice such as "10 accepted, 2 kept yours, 1 rejected."
- **Posted prices waiting (04, 2N; #591):** `/catalog/products/posted-prices` lists one row per product and vendor in two groups. "Worth a look" comes first: each row gives its reasons in words ("More than 1.5 times the last price") and has its own Record, off until a store is chosen, and Reject. "Ordinary changes" are recorded together by the page's one primary action, "Record 52 prices", which counts prices, not rows; each row can still be rejected. Every row shows the last recorded price and its date, each change with the date it was seen, and a "Record at" store. Afterwards a Notice reads "Recorded 52 prices. 3 are worth a look.", names anything left out with its reason, and focus moves to the list. The empty state reads "No posted prices waiting".
- **Posted prices (#264):** a vendor's page has a "Posted prices" card with "Check posted prices online", On or Off (`fetch_policy` `server_fetch` or `capture_only`), and the hint "The lookup helper reads this store's product pages for price changes. Some stores only work through Save to Kitchen ERP; leave this off for them." A vendor set to `none` reads "Pages from this store aren't saved or checked." While checks are paused, a squash line reads "Posted prices haven't been reachable since {date}; checking again {date}." with a secondary "Check now"; after it, "Asked the lookup helper for {n} pages."
- **Location card (1F):** the card stays compact.
  - Its "Prices here" section gives the last visit and "Spend: $41.20 over 2 visits in 30 days"; when part of that went on kitchen supplies (04, 2T), a line under it reads "Kitchen supplies: $7.60 of it". There is no kitchen supply page or nav item.
  - Its meta line reads hours · phone (a `tel:` link) · address · kitchen. A line under it says "Linked to OpenStreetMap · Refresh · Unlink", or "Not linked to OpenStreetMap · Link". Unlink forgets the link and keeps every value.
  - "Link" opens a dialog modeled on Find nearby. It lists the OSM places within 250 m of the pin, nearest first, each with its distance, kind and address. A place already linked to another location is shown disabled with "Linked to {name}". Choosing one shows "Will fill: {fields} · Keeps your: {fields} (you edited it)" before "Link" writes anything. The dialog names its states: "Searching near this pin…", "No OpenStreetMap places within 250 m.", and lookups off.
  - A "Sources" disclosure lists where each value came from, in one sentence pattern: "From OpenStreetMap (node 123), checked {date}", "From the file {name}, imported {date}", "Suggested by {tool}, accepted {date}". A value a person changed since then has no source line: it was entered by hand.
  - The edit form has Phone (kept as typed; 7 to 15 digits and only `+ ( ) - .` besides), and shows each field's source as its hint while the field still holds that value.
  - A "Share in public export" checkbox in the edit form sets `publishable` (Phase 1 of 1F). A linked location shows it ticked and disabled, "Shared because it's linked to OpenStreetMap"; a stand shows it unticked and disabled, "Stands are never shared".
- **Find nearby:** opens a dialog containing the OpenStreetMap adoption flow, with its kitchen picker pre-set to the only kitchen when there is one. If there is no kitchen, the dialog says to add one first and links to Settings → Kitchens.
- **States:**
  - Empty list: "No vendors yet. Drop a pin on the map".
  - Empty map: "No locations yet. Click the map to drop a pin".

## Settings: users and passwords (#75)

**Users (admins only).**

- The members table has an "Edit" button per row, which opens a right-side drawer. The drawer follows 08's unsaved-input rule (D5).
- **Drawer form:** Display name, Email, and Role (Member, or Admin: also manages members and tokens). "Save changes" sends only what changed.
- **Signing in:**
  - "Deactivate {name}" (tomato) asks inline first. The prompt says they are signed out everywhere, that their API tokens stop working, and that reactivating later leaves the tokens revoked.
  - An inactive member shows "Reactivate {name}".
  - "Set a new password" (at least 8 characters) signs them out everywhere; the admin shares it privately.
- **Your own row:** the Role radios are disabled, and there is no Deactivate. The note reads "You can't remove your own admin access. Another admin can." The password section links to Settings, System. The household can never lose its last active admin.
- **After saving:** the drawer closes and the Notice confirms what happened.

**System (everyone).** A "Password" card sits between Status and Sessions: Current password, New password, and New password again. Changing the password keeps this session and signs out every other one. A wrong current password shows an inline error.

## Search palette (Search palette)

- **Container:** a centred dialog, 640px wide, over a scrim.
- **Input:** the search field with an Esc hint.
- **Results:** grouped (Ingredients, Products, Vendors, Recipes once Cook is built, then Actions), with the selected result in a neutral tint; herb is kept for actions. A recipe row shows its title with its "Uncommitted" or "Can't read" badge. An action row shows its section (Cook, Shop, Catalog, Settings, Home) on the right.
- **Footer:** keyboard hints.
- **States:**
  - Before typing: device recents or the hint (G15), then four common actions.
  - No results: "No matches for '…'" with Add product.
  - Error: "Search isn't working right now" with Try again.

## Sidebar (Sidebar)

As specified in 09. Visual details:

- Oat background with a `neutral-200` right border.
- The active section is an herb-tinted pill in weight 600; the active sub-page is a warm-white pill.
- Count badges are squash.
- The kitchen switcher sits in the footer above the signed-in user once Plan is built, shown only with two or more kitchens (S3; Phase 4 review, 2026-10-12, L7; laid out under Plan).

## Phone

All phone screens are 390px wide at design time and must work from 360px. Leave the top safe area clear; do not draw a status bar. The tablet range (up to 1023px) uses the same shell (G19).

**Tab bar (Phone tab bar).** 84px including the home-indicator area. Five tabs as specified in 09; Capture is a 56px herb circle raised above the bar.

**Home (Phone: home).**

- The "Kitchen ERP" wordmark top left, where the kitchen pill used to be (G13), and the avatar top right.
- The greeting title.
- The top three inbox items as 64px tappable rows, with "See all" expanding the list in place (G6).
- Recent purchases (three rows) in place of the list summary card. They stay once Plan is built: the phone Home gets no list panel, since the List tab is one tap away (Phase 4 review, 2026-10-12, L5).

**Purchases (Phone: purchases).** A drafts banner ("2 drafts to finish") above the purchase list; each row shows where, the date and line count, the total and a status pill. Once `plan` is a feature the second tab is List, and Purchases is reached from More with the same layout (L6).

**Capture sheet (Phone: capture sheet).**

- A bottom sheet over a scrim with a drag handle and the title "Capture".
- The detected store: "Near {vendor}", or "Last used: {vendor} · change" in a squash outline when location is unavailable (G2).
- Four 76px option rows, each with an icon tile, title and one-line description: Log a shelf price, Scan a receipt, Enter a purchase, Photograph a product (PD12).

**Photograph a product (PD11, PD12).**

- Opens the camera.
- After the first photo, it offers "Add another photo of this product" (up to four), each with a role.
- Sending shows a determinate upload bar, then the Notice "Photo saved. It'll appear in Needs you once it's identified."
- Errors are inline and keep the photo: "This photo is over 50 megapixels." and "This file isn't a photo we can read."

**Product review (Phone, PD17).**

- One column: a 120px photo band, then Match, the summary, Ingredient, Images (two-column tiles), Kind and Price.
- Alternatives open as full-width radio lists.
- Reject and Accept (56px) are anchored at the bottom.
- Cancel at the bottom.

**Shelf price (Phone: shelf price).**

- **Header:** a back button and the title.
- **Store:** shown as a tappable chip, labelled as a guess when it is one (G2).
- **Entry (G3):** one field accepts a barcode or a product name. Before typing, it lists the last five products logged at this store. Camera scanning is deferred (S1).
- **Price:** the matched product card, one large price field (36px Fraunces digits, decimal keypad) and an "On sale" checkbox.
- **Context card:** "Last paid here" and "Best known".
- **Footer (thumb reach):** "Save price" (56px) and "Save and scan another".
- **After saving (G4):**
  - "Save and scan another" keeps the store, clears product, price and On sale, returns focus to the entry field, and shows "Saved $X at {vendor}" for 3 seconds.
  - Plain Save returns to where Capture was opened.
- **Unknown barcode:** offer to create the product with the barcode pre-filled, in the same flow.
- **Lookup states:** pending shows a spinner in the field; an error shows inline with Retry.

**At the store (Phone: at the store).** The brief from 2026-09-25 (T4), built with 4C (17; Phase 4 review, 2026-10-12). This screen is one stop of a chosen trip plan, at `/plan/trips/:id/stop/:seq`, reached from the trip page's stop and from "Next stop":

- **Header:** "Stop 1 of 2 · {kitchen} list", the store name, basket progress and the estimated cost here.
- **"Get here" list:** 28px check circles. Each row's price is a 44px button, and editing it records a shelf price observation; edited prices show a neutral tint.
- **"Cheaper at stop 2":** lists deferred items, with a "Get here" override.
- **Footer:** an anchored "Done here · record purchase" button creates a purchase linked to the trip plan.

The 4C layout, with the brief's semantics made exact (S1):

- **Header:** a back link to the trip, "Stop {seq} of {n} · {kitchen} list" as the h1, the store name and address line, then a progress strip: "{checked} of {m} in the basket" and "About ${x} here", which re-sums as prices are edited and items checked. A stop already done shows "Done {time} · {n} lines recorded" with a link to its purchase and no controls.
- **This stop's items** ("Get here"): one row per item planned here, oldest first, with a 28px check circle at the left (44px hit area), the item's name and the amounts as written ("2 lb · 1 bunch"), the planned packs ("2 packs of 16 oz"), the product in a caption, and the price as a 44px button at the right. A claimed item shows its claim chip. "stale" in squash marks a planned price older than the stale window.
  - **Editing a price** opens a row beneath: price, quantity and unit, with a decimal keypad, Save and Cancel. A saved edit tints the row neutral and reads "edited"; the plan's figure stays visible as a caption ("planned $4.29"). Editing records nothing by itself: what it records is decided by "Done here".
  - **Checking** ticks the circle and moves the row to the foot of the group under a thin rule; unchecking moves it back. The ticks are held on this screen and become the list's checks when "Done here" records them, so a tap that fails to reach the server loses nothing.
- **"Cheaper at stop {m}":** the items assigned to later stops that this location could also fill, each with the difference ("+$0.80 here") and a 44px "Get here" button, which moves the item into this stop's group at this location's price (or the edited one) and marks it `got_here`. An item this location cannot fill is not listed.
- **Footer (thumb reach):** an anchored 56px "Done here · record purchase". It confirms inline, never in a browser dialog: "Record {n} items at {store} for ${total}? Prices you edited but didn't buy are saved as shelf prices." with Record and "Not yet", focus on "Not yet". With nothing checked it reads "Done here · nothing bought" and asks "Move on without buying anything here?".
- **After "Done here":** the Notice reads "Recorded {n} lines at {store} · Open the purchase" and, while stops remain, "Next stop: {store}" is the primary action; after the last, "Back to the trip", where predicted sits beside actual. A line bought at the planned, unedited price is flagged `planned_price` in the purchase; a price edited but not bought becomes one shelf observation (S1). As built, the screen stays on the stop's done view and the Notice offers "Next stop" or "Back to the trip" without navigating on its own; the stop route is a task screen, so the tab bar is hidden and the footer owns the bottom edge (Phase 4 build, 2026-10-13).
- **States:** "Loading…"; a plan with no chosen variant says "Choose a plan first" with a link to the trip; a 409 on a done stop refreshes into the done view; a failed "Done here" shows an Alert in the confirmation panel and keeps the checks.
- Every control is at least 44px, the check circle 28px, and the whole screen works at 360px with no horizontal scroll.

These phone screens are also the design brief for the Phase 6 native capture app.

## Tidy the catalog (#349)

`/catalog/cleanup` is reached from its Needs you row, not from the navigation. It lists what the catalog's checks (#342–#348) would have prevented, grouped in working order:

- duplicate ingredients;
- USDA links that name another food;
- categories: an ingredient without one, or one that looks misfiled;
- ingredient names;
- product names that repeat the brand or the pack;
- brands and kinds;
- an ingredient that is a kind of a broader one, to link, one at a time (issue 525).

Each row shows the subject (linked), before → after, and why, with **Accept** and **Skip**. A group shows 25 rows at a time, with "Show more" and **Accept these N** for the rows on screen. A category row has a picker prefilled with the guess (#370); a category nothing could guess has no Accept until one is chosen. Accepting calls the existing services: ingredient update, merge, preferred USDA reference, product update. Nothing changes on loading the page. A skip is stored by key (`cleanup_skip`, migration 0056). The key carries what the suggestion proposes, so a skip lasts until the data changes.

**Sure and guessed (issue 372).** Every suggestion has a `confidence`, `sure` or `guess`:

- A category is sure when the name settles it (`name`), the standard list files it (`standard`) or a store page did (`clip`). One taken from the household's ingredients with the same head noun (`catalog`) or from a USDA food group (`usda`) is a guess.
- A USDA relink is sure when the new record is a Foundation food that is raw or dry; any other relink is a guess. Unlinking is sure when the linked record never names this food and its USDA food group maps to another category than the ingredient's; a record in the same category may be another name for the food, and one naming this food in another form, or with either category unknown, is a guess (amended 2026-11-14, #517). The search for a food to relink to also looks for the record USDA names food first ("yak leg" → "Yak, leg, …, raw"), raw or dry records first, before offering to unlink (amended 2026-11-12).
- Ingredient names, merges, product names and brands come from rules and are sure.

**Accept these N** counts and applies only the sure rows, and rows whose category the person chose. A guess row carries a squash "Check this" badge and is accepted on its own, after a glance or a pick. The server enforces the same rule: `POST /catalog/cleanup/apply` with more than one key applies no guess without a chosen value and returns its key in `held`.

**Looks misfiled.** A categorized ingredient is offered another category when its name settles it (`categories.misfiled`, from `key_from_name`), the same way as the frozen rule: "frozen" in the name is offered frozen from any category; a fish or shellfish filed under meat is offered seafood; a canned, dried, fried or pickled food, or a seasoning, filed in a fresh case (produce, meat, seafood, dairy) is offered pantry or spices. A name never overrides a filing it can't rule out: a fish under pantry or frozen may be canned or frozen, "dried oregano" stays a spice, and "fish sauce" stays in the pantry. A food only named after a fish or shellfish ("oyster mushrooms", "oyster sauce", "fish sauce", "oyster crackers") isn't settled as seafood by its name at all, filed or not. These suggestions are sure.

**Load time.** The page answers in under 500 ms on a 500-ingredient catalog. The slow guesses, a USDA search per ingredient for a category or a relink, are kept per ingredient name in `cleanup_guess` (migration 0060) under a catalog version: a digest of the guessing rules and the latest USDA release. A name not kept, or kept at another version, is searched again on the next look. The worker looks through the catalog every 15 minutes while idle, so guesses are usually kept before anyone opens the page. The head-noun guess is worked out from one query on each look, so it follows the household's latest categories.
