# Personal data and this repository

Kitchen ERP is a household system. A running deployment holds receipt photographs,
itemized purchase histories, the household's email addresses, home coordinates, and
the coordinates of every shop and stand the household visits. The repository that
describes the system is meant to be public. The rule that reconciles those two facts:

**Nothing that came from a real receipt, a real retailer export, a real home, or a
real person is ever committed.** Not in a fixture, not in a test name, not in a
commit message, not in a screenshot, not in a branch that will be deleted.

## What counts as personal data here

- Receipt images in any format, and OCR text taken from a real receipt.
- Retailer exports: the right-to-know responses that `unbagged` parses, and
  anything derived from them. That data lives in the sibling `unbagged` repository's
  own gitignored `data/` directory and is never copied into this tree.
- Kitchen names and coordinates, and the coordinates of habitually visited
  vendor locations. Coordinates identify a household as surely as an address.
- Loyalty card numbers, masked tender lines, order numbers, email addresses,
  phone numbers, street addresses.
- Absolute paths under a home directory, which leak the account name and the
  names of neighbouring projects.

Public facts about a chain store (its name, its published address) are not
personal data on their own, but a list of the stores one household visits is.
Invent vendors for anything committed.

## Where real data may live

Only under `data/` at the repository root, which is gitignored, dockerignored,
bind-mounted at runtime, and refused by a commit hook even when force-added.
`data/imports/` is the place for a retailer export you intend to load into your
own deployment. Nothing under `data/` is read by any test, fixture generator,
or documentation build.

## What removing a receipt erases

Removing a purchase or a failed read (spec 04, 2H) erases only what it can:

- A receipt that never reached the price book has its photo file deleted from
  disk. Later backups don't contain it; earlier backups still do.
- A receipt whose prices were recorded is voided, not deleted, and keeps its
  photo as the record behind the voided prices.
- The text read from any photo is not erased. Stage results are append-only.
- A browser that already showed the photo may keep a private copy for up to a
  day (`Cache-Control: private, max-age=86400`).

## Product captures and photos

A page saved with the bookmarklet (spec 04, 2M) carries the product region's
visible text, which on a signed-in store can include the account name or the
cart. That text is removed once its proposal is accepted or rejected; earlier
backups still hold it. It is never sent off the machine. Product photos are
stored without EXIF, XMP or GPS data, and served only to a signed-in session or
token, with `Cache-Control: private`.

Retailer adapters show which stores a household uses, so they live in
`data/plugins/` or the private `kitchen-erp-products` repository, never here.
Their tests use invented retailers and hand-written pages.

The optional `kitchen-erp-products` helper is the only thing that sends product
data out: a barcode it looks up tells that provider what was bought. It reads only
the lookup queue, which holds what a person asked to look up (plus every unknown
scanned barcode if the household turns that setting on).

## Vendor exports

A **household** vendor export (spec 03, 1F) holds the household's notes, home
bases and the full list of stores it uses: it is personal data, and belongs under
`data/` like any other. A **public** export leaves those out, along with stands and
any location not marked for sharing. Even so, it is still a list of stores this
household chose, so read it before contributing it anywhere. The app never
publishes it for you.

An enrichment tool given a `vendors:read` token can read only the public export.
Whatever it sends to a model provider has left the house; the reference tool sends
public facts one vendor at a time, never kitchens, notes, purchases or receipt
text.

## The safeguards, and what each one covers

| Safeguard | Covers |
|---|---|
| `.gitignore` | Denies `data/`, backups, reference clones, every image, spreadsheet, archive, PDF and database suffix. One re-inclusion, `frontend/public/`, which CI size-checks. |
| `.dockerignore` | The same denials for the build context, so real data never reaches an image layer or a remote builder. |
| `tools/no_data_dir.py` (pre-commit) | Refuses any staged path under `data/`, a backup, or a reference clone, even via `git add -f`. |
| `tools/scan_pii.py` (pre-commit and CI) | Regex rules for emails, phones, street addresses, ZIP fragments, card numbers, masked tender lines, loyalty-length digit runs without a GS1 check digit, coordinate pairs, and home-directory paths, plus a literal denylist. Scans the tree and, in CI, every added line and commit message in history. |
| `tools/denylist.txt` (gitignored) | Literal strings that must never appear: your loyalty numbers, your addresses, the first three decimals of your home coordinates. Built with `tools/build_denylist.py`, which prints counts only. |
| `tools/denylist.hashes` (committed) | Salted digests of those same strings, so the literal tier runs in CI too. Inert without the salt. See "The denylist in public CI" below. |
| CI screenshot check | Fails if anything under `docs/screenshots/` is not a PNG, or is over 300 KB — far larger than a flat UI capture, and the size a photograph would be. |
| gitleaks (pre-commit and CI) | Secrets and tokens. |
| CI stray-file check | Fails if any data-shaped suffix is tracked outside `frontend/public/`. |
| CI re-inclusion check | Fails if `.gitignore` gains a `!` rule without a matching check. |

### Email addresses GitHub adds

GitHub can add a `Co-authored-by:` line with your email address when it squash-merges
a pull request, and no hook here sees that message before it lands. Turn on "Keep my
email addresses private" in GitHub's email settings, so it writes a `noreply` address.

Four Dependabot merges from before that carry the owner's address. The history scan
accepts the address on that line of those four commits only, listed by full hash in
`tools/scan_pii.py` (`COAUTHOR_EMAIL_COMMITS`). Any other commit still fails the scan.

## The denylist in public CI

The denylist is the scanner's strongest rule and the only one that knows anything
specific about this household, which is why `tools/denylist.txt` is gitignored. For
a long time that had a cost worth naming: a rule that lives only on one machine is
a rule that a pushed branch never gets. CI ran the regex tier alone.

It now runs both, without publishing anything:

- `tools/denylist.hashes` **is committed**. Each line is a salted SHA-256 of one
  denylist entry, with that entry's length. Matching is still by substring — a
  coordinate prefix has to match inside a longer coordinate — so the scanner hashes
  every window of a line whose length equals some entry's, and looks it up.
- The salt is **not** in that file. It lives in `tools/denylist.salt`, gitignored,
  and in the `KERP_DENYLIST_SALT` repository secret.
- GitHub therefore holds a random string in one place and a list of digests in
  another. Neither is worth anything without the other, and nobody can test a guess
  against the digests without the salt.
- Entry *lengths* are published, because the matcher needs them. "There is a
  six-character entry" is not a disclosure.

A pull request **from a fork** gets no secret — GitHub does not expose one to forked
workflows — so it runs the regex tier, exactly as every run did before. That is a
deliberate downgrade, not a failure, and the workflow prints which tier it ran.

The file carries one public canary string whose digest is checked on every CI run.
If the secret is ever mistyped or rotated out of step with the digests, the canary
stops matching and the build fails loudly. Without it, a broken salt would look
exactly like a clean scan — which is the failure mode that matters most here.

    make check-denylist          # prove the salt and the digests agree
    python3 -m tools.denylist --status   # report which tier would run, and why

Regenerate the digests with `python3 -m tools.denylist --write` after changing the
cleartext denylist; `tools/build_denylist.py` does it for you. Rotating the salt
means regenerating the digests and updating the secret in the same change.

Every suppression of the scanner is a line with a written reason:

    # pii-scan: allow documented placeholder UPC

Never suppress a whole file, never disable a rule to make CI green, never commit
with `--no-verify`.

## Synthetic data rules for tests and fixtures

- Email addresses use `example.com`, `example.org`, or `example.net`.
- Phone numbers use the 555 exchange.
- Masked tender lines end in `0000`.
- Vendors, stalls, and street addresses are invented. A fixture that carries an
  invented address suppresses the finding with a reason naming it as invented.
- Geography for tests and fixtures uses a **synthetic grid**: coordinates in the
  Pacific Ocean west of the Californian coast, latitude 33.0 to 34.0 and longitude
  -121.0 to -120.0. That region is inside the tile extract's bounding box, so the
  map still renders it, and it contains no home and no shop. The coordinate rule
  stands down inside tests and fixtures on that condition; the denylist's home
  coordinate prefixes still apply everywhere.
- Receipt fixtures are text (YAML) with the receipt image generated from that
  text at test time. No image is committed.
- **Screenshots are never taken of real data.** `docs/screenshots/` is produced
  only by `make screenshots`, which drives the demo stack (`compose.demo.yaml`) —
  its own database, its own volumes, its own port — filled by `kerp seed demo`
  with invented vendors and products. The capture asserts that a synthetic vendor
  is present and aborts if it is not, so pointing it at a real deployment fails
  rather than publishing a photograph of someone's groceries. No scanner can read
  pixels; this procedure is the control.
- The USDA reference table, map tiles, and any retailer export are downloaded or
  copied into `data/` locally and never committed.

## Reporting

If you believe real data has entered the working tree or history: stop, do not
push, and do not try to rewrite history alone. Removing a file from history needs
`git filter-repo` and a forced push that every clone must follow.

Security issues in the application itself, such as path traversal in receipt
upload, injection through OCR or model output, or an outbound request that
carries household data, are in scope for the same channel: GitHub's private
vulnerability reporting on this repository. Do not attach a real receipt to a
report.
