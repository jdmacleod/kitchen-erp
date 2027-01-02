# 19 — Phase 6: Receipt Capture on iPhone

**Status: approved 2026-12-27; 6A built 2027-01-01 (#631), 6B under way (#637),
6C under way (#641), 6D under way (#668).**
The rulings are folded into the text and listed at the end. R1 waits for nightly
backups (#551) to be running; they were merged on 2026-12-31, and 6A was built at
the owner's word, since no paper depends on it until the phone syncs (6C).

Paper receipts have to travel home uncrumpled before they can be photographed.
This phase removes that trip. An iPhone app scans the receipt at the store, names
it by date and store, keeps it, and sends it to the household's server once the
phone is back on the home network. The server reads it exactly as it reads an
upload today.

The app is a camera, a filing drawer and a courier. It recognises no text, runs
no model and reads no prices. This narrows the Phase 6 sketch in
`05-later-phase-design-notes.md`, which had on-device text recognition, manual
purchases, shelf prices, barcode scanning and creating stores from the phone.
Those are deferred, not dropped (see "Out of scope"). One part returns in a
smaller form: at a store the system does not know, the phone supplies where it
is, and the server proposes the new store for a person to accept.

Sub-phases: **6A** the server's side, **6B** scanning, naming and keeping
receipts with no server at all, **6C** syncing, **6D** new stores. 6A and 6B can
be built in either order; 6C needs both, and 6D comes last. No receipt is thrown
away on the strength of this until nightly backups are running (#551; R1).

## What exists, and what gets in the way

- `POST /receipts` takes an image with `captured_at`, `lat` and `lon`. The same
  file sent twice returns the same document however late the second copy arrives,
  because it is matched by its hash. That outlasts the 24-hour `Idempotency-Key`.
- **Only page 1 of a PDF is read** (`ingest/raster.py`). A document scanner's
  multi-page PDF would lose the rest of a long receipt without saying so.
- **Coordinates alone can decide the store.** Any location within
  `INGEST_LOCATION_RADIUS_M` (300 m) scores 0.7, over the 0.55 that counts as
  confident (`ingest/header.py`). A receipt scanned at home, near an unrelated
  shop, could be filed under that shop.
- There is no token scope for capture: the phone would need full access.
- `GET /vendor-locations` is paged and has no way to ask "has anything changed?".
- No file name is kept, by the ruling on #457.
- A receipt from an unknown store reaches review with no store. A person then
  makes the vendor and its location by dropping a pin on the map, and returns to
  the receipt to choose it. Yet the header stage has usually read the store's
  name, address, phone and store number already, and the server can look up
  shops in its own map extract with no network (`services/place_search.py`).
- The default deployment is plain HTTP on the home network.

## Decisions

- **iOS 26 or later, iPhone, SwiftUI.** No third-party dependencies without a reason.
- **Capture never waits.** Scanning works with no server, no network and no
  location permission. Nothing the app cannot work out may block saving a scan.
- **The name is a label, not data.** `2026-12-27-larkspur-market` helps a person
  find a scan on the phone. The server is sent the store's id and the scan time,
  never the name, so #457's ruling stands. The purchase date is still read from
  the paper.
- **GPS stays on the phone.** Location is compared with the saved store list on
  the device. Only the resulting store id is sent; `lat` and `lon` are left out.
  The one exception is a store the person marks as new (6D): its position is
  what is being reported.
- **One receipt is one image.** The app joins a receipt's pages top to bottom
  into a single JPEG. Joining is layout, not reading.
- **A scan's bytes never change once saved.** They are encoded once, hashed and
  sent as they are on every try. This is what makes a late retry safe.
- **The phone only adds.** It never edits or deletes anything on the server.

## 6A — Server

**Token scope.** `receipts:capture` allows `POST /receipts` and
`GET /capture/stores` and nothing else. It cannot read a receipt, purchase or
price. It joins `SCOPES`, `TokenScope` and the tests in `test_scopes.py`.

**Store list.** `GET /api/v1/capture/stores` returns every active location of an
active vendor in one response: id, vendor name, location name, latitude and
longitude as strings, and `parent_location_id`. No notes, store codes or
kitchens. It carries an `ETag`; `If-None-Match` answers `304`.

**Store hint.** `POST /receipts` gains two optional fields, sent together:

| Field | Meaning |
|---|---|
| `store_id` | The location the phone filed the receipt under |
| `store_source` | `nearby` (the phone's guess) or `person` (chosen or confirmed) |

They are stored on `receipt_document` as `capture_location_id` and
`capture_location_source` by a reversible migration, and join the idempotency
hash. An unknown or inactive `store_id` never refuses the receipt: the hint is
dropped and the response says so: `store_hint` is `kept`, `dropped`, or null when
no store was sent.

In location matching, `nearby` counts as proximity does today. `person` settles
the store, unless a printed store number or phone belongs to a different
location; then both go to review as candidates. Either way the store stays
editable in review and nothing commits by itself.

**While it waits.** The upload history shows the hinted store and the scan date
until the header has been read, which tells waiting receipts apart (#457).

**Connecting a phone.** Settings gains "Connect a phone": it creates a
`receipts:capture` token and shows a QR code with the server's address, the
token's id and the token. The code is shown once. The phone is listed with the
other tokens and revoked there.

The code holds one line of JSON, version 1:
`{"v":1,"address":"http://kitchen.local:8080","token_id":"…","token":"kerp_…"}`.
`POST /api/v1/capture/phones` makes the token and returns the code as rows of
squares. It keeps no replay of its answer, which would store the token in the
clear. The address is filled in from the browser and can be changed, because the
computer may reach the server by a name the phone can't. A page opened at
`localhost` offers the address `make up` found instead (`SERVER_ADDRESS` overrides
it; System shows it), and an address that means the phone itself is refused. The
page then waits for the phone's first request and says it is connected; until then
it lists what to check (#643).

**Proving the server.** Home addresses such as `192.168.1.20` exist on other
networks too, and a phone must not hand its token to a stranger's device.
`POST /api/v1/capture/hello` takes the token id and a random nonce, with no
authentication, and returns an HMAC of the nonce keyed by the stored token hash.
The phone sends its token and receipts only after that answer checks out. An
unknown id gets an answer of the same shape. The answer is `proof`: HMAC-SHA256 of
the nonce (16 to 128 characters), in lower-case hex, keyed by the token's SHA-256
written as lower-case hex text. This stops accidents, not someone
listening on the home network; TLS is the answer to that, and works unchanged.

### Acceptance criteria

- **6A.1** A `receipts:capture` token can upload a receipt and read the store list; every other route answers `403 insufficient_scope`.
- **6A.2** The store list holds active locations only, has no fields beyond those named, and answers `304` when nothing changed.
- **6A.3** A `person` hint settles the store; with a different location's printed store number, the store is left for review with both candidates.
- **6A.4** A `nearby` hint scores as proximity does and is outranked by a printed store number.
- **6A.5** An unknown or inactive `store_id` still stores the receipt, without a hint, and says so.
- **6A.6** An upload without the new fields behaves exactly as before.
- **6A.7** The same bytes sent again after the idempotency window return the same document and create nothing.
- **6A.8** `hello` returns the right HMAC for a live token; unknown and revoked ids get an answer that does not verify and cannot be told apart by shape.
- **6A.9** The waiting row shows the hinted store and scan date.
- **6A.10** The migration reverses cleanly and the OpenAPI document matches.

## 6B — Scan, name, keep

**Scanning.** The app opens on its receipt list with one primary action, "Scan a
receipt". It uses the system document camera (`VNDocumentCameraViewController`),
the one Notes offers: edge detection, automatic shutter, straightening and
retake. One scanning session is one receipt. A second page is for a receipt too
long for one shot, and the screen asks for pages in order without overlap, since
rows scanned twice would be read as bought twice.

**Joining.** Pages are scaled to the same width and stacked. The result stays
within the server's limits, 32 MB and 50 megapixels, with margin. The separate
pages are kept until the server has the receipt.

**First run.** A phone with no receipts and no server gets a short introduction
(#648): what the app does, connecting, and the first scan. It can be left at any
point, doesn't come back by itself, and can be opened again from the settings.

**Permissions.** Each is asked for once, by itself, when the person has just chosen
something that needs it, and never as a screen opens. The settings list all four,
with what each is for.

| Permission | Asked for |
|---|---|
| Camera | On the first scan, of a receipt or the server's code |
| Local network | While connecting, after an explanation |
| Location, "While Using" | On the naming screen, from "Suggest stores from where you are", or in the settings |
| Badge | Once a receipt has reached the server, or in the settings |

**Naming.** When the scanner opens, the app looks for one location fix, if that is
allowed. It never tracks. The name is `{date}-{store}`:

- The date is the scan's local date.
- The store is the vendor's name in lower case with hyphens. A second receipt
  with the same name ends in `-2`.
- A store is suggested when one is within 150 m, the fix is good to 65 m or
  better, and the next store is at least 75 m further away. These are starting
  values, to be tuned on real use.
- Otherwise, for example at a market with several stalls or in a shopping centre,
  the name ends in `unknown-store` and the nearest few are offered.

After a scan, one screen shows the image, the name and the store. "Save" is
already the default. Tapping the store opens the nearest, then recently used,
then all stores with search. Choosing or confirming one makes it `person`;
saving without touching it leaves it `nearby`. The date in the name can be
changed for an old receipt; it changes only the label.

**Keeping.** Scans live in the app's own storage with complete file protection,
excluded from device backups so they never reach iCloud (R5), and never in
Photos. A phone lost before it syncs therefore loses those receipts, which is
why the count of unsynced ones is always in view. Each has one state, in words:

| State | Meaning |
|---|---|
| Waiting to sync | Only on this phone |
| Sending | An upload is running |
| On the server | The server answered with its document id |
| Needs attention | The server refused it; the reason and what to do |

The list says how many are only on this phone. Deleting one of those asks first.
A receipt on the server is removed from the phone after 30 days (R4).

### Acceptance criteria

- **6B.1** In airplane mode with location denied, a receipt can be scanned, named by hand and found again after the app is force-quit and the phone restarted.
- **6B.2** From opening the app to a saved, named receipt takes at most three taps at a known store.
- **6B.3** One store in range names the receipt; two close together, a poor fix, or none in range leaves `unknown-store` and offers choices.
- **6B.4** A three-page scan becomes one upright image in page order, within the limits.
- **6B.5** The saved file's bytes and hash are identical before and after a relaunch.
- **6B.6** Nothing is written to Photos, and no request is made outside the configured server.
- **6B.7** A full disk or an interrupted save never leaves a receipt listed without its image, or lost without a message.
- **6B.8** VoiceOver, the largest text sizes and both appearances work on every screen.

## 6C — Sync

**When.** The app syncs when it is opened, after a scan, and on "Sync now". It
also asks iOS for background refreshes. iOS decides whether and when those run,
so the app never promises them: receipts may wait until it is next opened, and
the icon's badge, once allowed, counts those still only on
the phone. "Always" location, to wake
the app on arriving home, is not asked for (R3).

**How.** Say `hello` and check the answer; refresh the store list; then send
receipts oldest first, one at a time. When the app is left, it asks iOS for a
little extra time (usually about 30 seconds) to finish; what is left over waits
for a background refresh or the next opening. A background `URLSession` would go
on for longer, but iOS would need a copy of each scan that it can read while the
phone is locked, so it is not used (ruling of 2027-01-01). A background refresh
on a locked phone sends nothing and asks for another. Failing to reach the server is normal
away from home and shows as "Waiting for home", not as an error.

After three days without the server, with a receipt that has waited as long and
the phone on Wi-Fi, the list says since when and offers the connection check
(#649). The app can't know that it is at home without "Always" location (R3), so
it asks rather than claims. On the web, Settings > API tokens shows when each
phone last connected, and says so when that is over a week ago.

`hello` doesn't say that a phone's access was removed. But an answer of the right
form that doesn't verify comes from a Kitchen ERP server that doesn't know this
phone, so the app asks for a new code; any other answer is another device. When
the server answers `store_hint: dropped`, the app says so beside the receipt.
Disconnecting stops a round at once, and what it hadn't sent waits for the next
server.

| Answer | What the phone does |
|---|---|
| `200` or `201` with a document id | Marks it "On the server" |
| No answer, `5xx`, `429` | Keeps it, tries later with growing gaps |
| `401`, `403` | Stops syncing, keeps everything, asks to reconnect |
| `413`, `415`, `422` | "Needs attention"; the others carry on |

Every try sends the same bytes with the same `Idempotency-Key`. After the key
expires, the file hash still prevents a second copy. One rare case remains: if
the first answer is lost and the receipt is then removed on the web, the retry
brings it back, as any re-upload does today.

**Finding the server.** A router can give the server another address, so the phone
keeps up to five (#646). The code may hold `addresses` beside `address`, and the store
list's answer names them again at each sync, so a new one is usually known before the
old one stops working. They come from `SERVER_ADDRESS`, which `make up` fills with the
host's IP address and, where it has one, its `.local` name. The phone asks the address
that last worked and, if it is slow, the others; the first to pass `hello` is used and
remembered. Every address follows the same rule on plain HTTP. It can also be changed
by hand in the app, keeping the token and the receipts.

**Checking the connection.** "Check connection", in the settings and beside the
list's message, goes through the network, the Local Network permission, an answer
at any known address, a Kitchen ERP server, this phone's access and the store
list. It stops at the first that fails and says what to do (#647). It sends no
receipt. "Copy report" gives the steps, error codes and build, and never the
key, the addresses, a store or anything from a receipt.

**Store list.** The last good list is used however old it is, and its age is
shown in Settings. When a store has left the list, waiting receipts keep their
label and the server drops the hint. A hint is worked out at scan time and not
revised, but a store can be chosen until the receipt is sent.

**Network.** The app declares `NSAllowsLocalNetworking` and a local network
usage message, and explains how to turn the permission on when it was refused.
Any other plain-HTTP address is refused. The token is kept in the Keychain, on
this device only.

### Acceptance criteria

- **6C.1** Ten receipts scanned offline all arrive once each when the server returns, with their stores and scan times.
- **6C.2** Losing the connection after the server stored a receipt but before its answer creates no second document, both within and after 24 hours.
- **6C.3** Killing the app during an upload loses nothing.
- **6C.4** A server that fails the `hello` check receives neither the token nor a receipt.
- **6C.5** A revoked token stops syncing, keeps every receipt, and resumes after reconnecting.
- **6C.6** One refused receipt does not hold up the others.
- **6C.7** A store added on the web can be suggested on the phone after the next sync.
- **6C.8** No receipt that is only on the phone is ever removed automatically.

## 6D — New stores

The aim is that a first visit to a store costs one tap at the store and one
accept at home, with nothing typed, and that later visits cost neither.

**On the phone.** When no known store fits, the save screen offers "New store"
beside the nearest ones; it is also in the store picker, for a new shop next door
to a known one. Tapping it records, with the scan:

| Kept | Why |
|---|---|
| An id made on the phone | Ties several receipts, and retries, to one new store |
| Position, its accuracy and the time | Where to put the pin |
| A name, optional | Shown in the label; blank is fine, because the receipt prints it |

The tap is deliberate and never assumed. Without it, a receipt scanned on the
kitchen table would report the kitchen as a shop. With no usable fix, "New store"
still works and the pin is placed at review. A fix is usable up to 200 m and two
minutes old; a receipt opened later from the list has none, because the phone may be
anywhere by then.

Asking for the location waits for this tap when it has not been allowed before, and
the screen says first that the position goes to the server with the receipt.

Until it is accepted, the phone treats the new store as one of its own: a second
visit within range suggests it, so a week away from home makes one proposal, not
several. Unnamed, it reads `2026-12-27-new-store`.

**Sync.** `POST /receipts` takes `new_store_id`, `new_store_name`, `lat`, `lon`
and `accuracy_m` in place of `store_id`; sending both is refused. The position is
kept on the proposal, not on the receipt, so it cannot score as nearness to the
shop next door. The first position and the first name sent are the ones kept; a
later receipt fills in only what is missing. A file the server already has makes no
proposal, and the answer's `store_hint` is then `dropped`; otherwise it is `kept`.

**The proposal.** Once the header has been read, the server fills in a proposed
store. Each value shows where it came from:

| Field | First choice | Otherwise |
|---|---|---|
| Name | The person's, then the name printed on the receipt | The map's |
| Address, phone | Printed on the receipt | OpenStreetMap, when enabled |
| Store number | Printed; saved so that later receipts match by it | Blank |
| Pin | A shop of a like name in the map extract, near the position | The phone's position |
| Kind | From the map's or OpenStreetMap's kind of shop | Independent |
| Opening hours, website | OpenStreetMap, when enabled | Blank |
| Kitchen | The nearest | — |

The map extract is local and needs no network. Overpass is asked only when the
household has turned it on, as today, and is given the position rounded to about
110 m rather than where the phone stood. Apple's place search is not used: it would
send the position to Apple, and its terms for keeping results are unclear.
Printed text is untrusted, like all receipt text: it is checked as the edit form
checks it.

**Known after all.** Before proposing, the server looks for what it already has:

- The printed store number, or a phone only one branch has, belongs to a known
  location: the receipt is filed there and nothing is proposed. A store number
  counts only when the printed name is like that vendor's, or none was read, since
  chains number their stores alike. A like name never files a receipt by itself.
- The name matches a known vendor: the proposal is a new location of that vendor,
  not a second vendor.
- A location of a like name lies within 150 m: the proposal leads with "This is
  {store}", and creating a new one is the second choice.

**Review.** Proposals are one inbox row, "New stores". Each opens on a form
already filled in, with the receipt's top beside it and the pin on a small map.
"Add store" creates the vendor if needed and its location in one transaction, and
sets the store on every receipt of that proposal whose draft has none, with the
same effects as choosing a store in review. It is private (`publishable` false).
"This is {store}" files the receipts there instead. "Not a store" closes the
proposal. A receipt never waits for any of this: it can be reviewed and given a
store by hand at any time, and its proposal then closes if no other receipt needs
it. No vendor or location is written without that click (non-negotiable 8).

When a proposal is decided, its copy of the phone's position is erased.

**Back to the phone.** `GET /capture/stores` also lists the user's decided
proposals: the phone's id, the outcome (`accepted`, `matched` or `dismissed`) and,
for the first two, the location. They count towards the `ETag`. At the next sync:

- `accepted` or `matched`: the phone swaps its own entry for the real one, renames
  the receipts it still holds, and suggests that store from then on.
- A new store the server never heard of, because another store was chosen after all,
  is forgotten once no receipt on the phone uses it.
- `dismissed`: the phone deletes its own entry and stops suggesting it. Receipts
  it still holds become `unknown-store`; unsent ones go without a store.

A receipt that arrives carrying an id already decided takes that outcome: the
location, or no store when dismissed. It never reopens the proposal. A proposal
that closes because its receipts were given a store by hand counts as `matched`
when they all name one location, and as `dismissed` otherwise.

**Data.** `store_proposal` holds the phone's id (unique per user), position,
accuracy, proposed fields with their sources, status (`waiting`, `ready`,
`accepted`, `matched`, `dismissed`), the resulting location, and who decided.
`receipt_document` gains a nullable link to it. It is a table of its own because
`vendor_suggestion` proposes single fields for vendors that already exist. The
migration is reversible.

### Acceptance criteria

- **6D.1** At an unknown store, offline, "New store" and Save are enough to keep the receipt; no typing is required.
- **6D.2** After sync and reading, a fixture receipt with a printed name, address, phone and store number gives a proposal with all four, each with its source.
- **6D.3** One accept creates the vendor and location and sets the store on every draft of that proposal; a failure part way creates nothing.
- **6D.4** Three offline receipts from one new store give one proposal; retries add none.
- **6D.5** A new branch of a known vendor is proposed as a location of that vendor.
- **6D.6** A printed store number of a known location files the receipt there, with no proposal.
- **6D.7** A new store 40 m from a known one is not filed under the known one.
- **6D.8** The next receipt from an accepted store is matched by its printed store number, from the phone or the web.
- **6D.9** With Overpass off, the whole path makes no outbound request; with no map extract either, the proposal still forms from the receipt and the position.
- **6D.10** With no fix, the proposal asks for a pin and cannot be accepted without one.
- **6D.11** A receipt whose header cannot be read still gives a proposal, with the position and any typed name.
- **6D.12** Receipt text holding an instruction or markup is shown as plain text and changes nothing else.
- **6D.13** After a decision the phone's position is gone from the proposal.
- **6D.14** After the next sync, the phone suggests the accepted store by name.
- **6D.15** After "Not a store" and a sync, the phone no longer suggests it, and a late receipt carrying its id is stored with no store and no new proposal.

## Building and testing

- The app lives in `ios/` in this repository, so the contract and its client
  change together (R6). Its networking types are checked against
  `docs/api/openapi.json`.
- The signing team, bundle identifier and any server address live in an untracked
  configuration file with a tracked example.
- Naming, store choice, joining and the sync states are plain Swift with unit
  tests. The document camera needs a real iPhone, so scanning has a short manual
  checklist. The `ios/` tests run in CI on a macOS runner only when `ios/` or the
  API document changes.
- Before 6B is called done, joined images are checked against today's uploads
  with `kerp reading-benchmark`, reporting counts only. A very tall image may be
  shrunk before it is read; "Read long receipts in overlapping slices" in
  `TODOS.md` covers that.
- Fixtures use invented stores and the synthetic grid in `SECURITY.md`. No
  scanned receipt, screenshot of one, or real store list enters the repository.

## Out of scope

Text recognition or models on the phone; barcode scanning; shelf prices and
prices from photos; scanning items while shopping; manual purchases; accepting or
editing stores on the phone; proposing stores for receipts uploaded on the web,
which carry no position; review, lists, trips and recipes; syncing away from home;
Android, iPad and Watch layouts; and App Store distribution. Capture comes first,
and its use decides which of these is worth specifying next.

## Is it working?

After four weeks, look at four things, as counts only: the share of new receipts
that came from the phone, the share whose suggested store was kept in review, the
median days from scan to server, and the share of new stores accepted without
changing a field. If most receipts still arrive another way,
find out why before adding features.

## Rulings (2026-12-27)

- **R1 — When to build.** After nightly backups are running (#551), because the paper is thrown away and the server's copy becomes the only one.
- **R2 — Long receipts.** The phone joins the pages into one image; the server's readers do not change.
- **R3 — Syncing without opening the app.** Best-effort background refresh and a badge. No "Always" location.
- **R4 — How long the phone keeps a sent receipt.** 30 days.
- **R5 — Device backups.** Scans are excluded, accepting that a phone lost before syncing loses them.
- **R6 — Where the app lives.** `ios/` in this repository.
- **R7 — Signing.** A paid Apple developer account, so the app does not stop opening after 7 days.
- **R8 — When to throw the paper away.** The app says "On the server" and leaves the choice to the person.
- **R9 — Reporting a new store.** One deliberate tap, never automatic; otherwise a receipt scanned at home would propose the home as a store.
- **R10 — Creating a new store.** A person accepts each one, keeping non-negotiable 8; a duplicate vendor would split its price history. Revisit when the share accepted unchanged is known.
