# 19 — Phase 6: Receipt Capture on iPhone

**Status: draft, 2026-12-27. Not approved for implementation.** The points that
need a ruling are listed at the end (R1–R8); the text below is written as if each
recommendation were taken.

Paper receipts have to travel home uncrumpled before they can be photographed.
This phase removes that trip. An iPhone app scans the receipt at the store, names
it by date and store, keeps it, and sends it to the household's server once the
phone is back on the home network. The server reads it exactly as it reads an
upload today.

The app is a camera, a filing drawer and a courier. It recognises no text, runs
no model and reads no prices. This narrows the Phase 6 sketch in
`05-later-phase-design-notes.md`, which had on-device text recognition, manual
purchases, shelf prices, barcode scanning and creating stores from the phone.
Those are deferred, not dropped (see "Out of scope").

Sub-phases: **6A** the server's side, **6B** scanning, naming and keeping
receipts with no server at all, **6C** syncing. 6A and 6B can be built in either
order; 6C needs both.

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
- The default deployment is plain HTTP on the home network.

## Decisions

- **iOS 27 or later, iPhone, SwiftUI.** No third-party dependencies without a reason.
- **Capture never waits.** Scanning works with no server, no network and no
  location permission. Nothing the app cannot work out may block saving a scan.
- **The name is a label, not data.** `2026-12-27-larkspur-market` helps a person
  find a scan on the phone. The server is sent the store's id and the scan time,
  never the name, so #457's ruling stands. The purchase date is still read from
  the paper.
- **GPS stays on the phone.** Location is compared with the saved store list on
  the device. Only the resulting store id is sent; `lat` and `lon` are left out.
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
dropped and the response says so.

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

**Proving the server.** Home addresses such as `192.168.1.20` exist on other
networks too, and a phone must not hand its token to a stranger's device.
`POST /api/v1/capture/hello` takes the token id and a random nonce, with no
authentication, and returns an HMAC of the nonce keyed by the stored token hash.
The phone sends its token and receipts only after that answer checks out. An
unknown id gets an answer of the same shape. This stops accidents, not someone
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

**Naming.** When the scanner opens, the app asks for one location fix ("While
Using"). It never tracks. The name is `{date}-{store}`:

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
excluded from device backups (R5), never in Photos. Each has one state, in words:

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
the icon's badge counts those still only on the phone (R3).

**How.** Say `hello` and check the answer; refresh the store list; then send
receipts oldest first, one at a time, through a background `URLSession` so an
upload under way survives leaving the app. Failing to reach the server is normal
away from home and shows as "Waiting for home", not as an error.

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
prices from photos; scanning items while shopping; manual purchases; creating
stores from the phone; review, lists, trips and recipes; syncing away from home;
Android, iPad and Watch layouts; and App Store distribution. Capture comes first,
and its use decides which of these is worth specifying next.

## Is it working?

After four weeks, look at three things, as counts only: the share of new receipts
that came from the phone, the share whose suggested store was kept in review, and
the median days from scan to server. If most receipts still arrive another way,
find out why before adding features.

## Rulings needed

- **R1 — When to build.** The December follow-ups plan puts Phase 6 out of scope and backups first (#551). *Recommendation:* approve this document now and start 6A after nightly backups are running.
- **R2 — Long receipts.** Join pages on the phone, or teach the server to read every page of a PDF. *Recommendation:* join on the phone; it needs no change to the readers.
- **R3 — Syncing without opening the app.** Best-effort refresh and a badge, or also wake the app on arriving home, which needs "Always" location. *Recommendation:* the badge first.
- **R4 — How long the phone keeps a sent receipt.** *Recommendation:* 30 days, which also covers a server problem until backups have proved themselves.
- **R5 — Device backups.** Including scans protects unsent ones if the phone is lost, but may copy receipts to iCloud. *Recommendation:* exclude them, and keep the time before syncing short.
- **R6 — Where the app lives.** `ios/` here, or a repository of its own. *Recommendation:* here.
- **R7 — Signing.** Free signing expires after 7 days, which would strand unsent receipts behind an app that will not open. *Recommendation:* a paid developer account.
- **R8 — When to throw the paper away.** *Recommendation:* the app says "On the server" and leaves the choice to the person.
