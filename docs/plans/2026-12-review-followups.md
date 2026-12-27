# Kitchen ERP: follow-ups from the 2026-12-26 service review

Status: approved 2026-12-26. This is the implementation plan on its own; the review record behind it is
not kept here. Labels such as "d7", "uc1b", "H1" and "CAP4" name decisions and findings from that review.

## Implementation plan

### Context

Household usage (row counts, 2026-12-26): 137 purchases, 833 products, 240 recipes, 0 shopping-list items ever, 0 trip plans
ever, 4,377 flyer offers read over 8 weeks with 0 confirmed, 1 user. The service takes data in
well and gives little back. Phases 5 and 6 are out of scope. Receipt capture friction is
monitored, not planned here.

What already exists (do not rebuild):

- `kerp backup --out DIR` / `kerp restore --from DIR` (`backend/app/services/backup.py`,
  tested by `test_backup.py`); nothing schedules them.
- `/health` checks rendered on Settings → System (`check_model_server` with an address summary,
  #548); the sidebar dot turns amber on `degraded`.
- Flyer offers: `GET /flyer-offers/queue` (watched / other groups by vendor + printed name),
  `POST /flyer-offers/decide` (links every current offer of that name and upserts
  `flyer_alias`, so next week's offer links itself), `GET /flyer-offers/current` (linked offers
  only) and Home's `OffersCard` ("This week's offers", hidden when empty).
- Relevance (`services/flyer_relevance.py`) keeps an offer when its name matches, by pg_trgm
  strict word similarity, a product bought in the last 365 days, that product's ingredient, a
  recipe ingredient, or a list item. It records only the kind (`purchased`, `recipe`, ...), not
  which product or ingredient matched.
- Suggestions (`flyer_offers._suggest`): alias, fuzzy alias, else the catalog shortlist without
  the model. The model ranker runs only for `watched` offers. Today: 123 queue groups, 108 with
  no suggestion; 0 of 693 ingredients watched; so the inbox row never shows and Home's card is
  always empty.
- Shopping list: "Add to list" on ingredient and recipe pages (`AddToListPanel`), "Add from
  recipe" on the list, and an empty state naming those routes.

### Part 1: Protect the household data

1.1 Nightly backup. A `backup` Compose service runs the new `kerp backup-nightly` loop. It reuses
the api image (`api` gains an `image:` name and `backup` and `worker` use it, so no extra build
lands on the near-full disk), with `environment: *app-env`, `depends_on: db: service_healthy`,
`./data:/data:ro` (receipts and photos, which `backup()` copies) and
`${BACKUP_PATH:-./backups}:/backups` (`./backups` gitignored). It sits on the `backup` profile, and
`make up` starts it in a separate final step only when `BACKUP_ENABLED=true`:
`docker compose --profile backup up -d backup || echo "Backups not started: backup drive not
mounted (see docs/operations.md)"`, so an unplugged drive never fails a deploy. Observed on the
household host (2026-12-26): binding a missing path under `/Volumes` fails with "mkdir …
permission denied" and creates nothing, so the service cannot start while the drive is away.
`make up` and `docker compose config` work with `BACKUP_PATH` unset; a CI step runs
`docker compose config` with it unset. New settings, each in `.env.example` and forwarded through
`app-env`: `BACKUP_ENABLED` (default false), `BACKUP_AT` (default 03:30), `BACKUP_KEEP`
(default 7), `DISK_WARN_GB` (default 5). Disabled: the loop idles and logs once. An unset
`BACKUP_PATH` is not detected as such (the container only sees `/backups`); the marker guard is
what keeps backups out of `./backups`. Services reusing the api image set `pull_policy: never`
so Compose doesn't try to pull it; `make up` builds api first, then starts the backup step, and
the worker's build comment is updated (one image gives one `kerp --version` identity).
`docs/operations.md` says `make up` is the only supported deploy path (a bare `docker compose
down` or `up --remove-orphans` can stop the profiled service). Checked in the api container on
2026-12-26: `zoneinfo` resolves `HOUSEHOLD_TIMEZONE` values, and `shutil.disk_usage("/data")`
reports the host volume (9.9 GB free, matching `df`).
Other stacks: `compose.e2e.yaml` and `compose.demo.yaml` override `backup` with
`profiles: ["never"]` and `volumes: !override []`, and pin `BACKUP_ENABLED: "false"` in their
env anchors, so neither stack can mount the household `./data` or write to the household
backup drive (an e2e run would otherwise store the e2e database as that day's household backup
and the real nightly run would skip). `tools/check_compose_env.py` gains a check that the merged
e2e and demo configs have no `backup` service running, no `./data` bind and backups disabled;
`make check` runs it.
Scheduling: the loop computes the next `BACKUP_AT` in `HOUSEHOLD_TIMEZONE` from wall-clock time
each iteration (no single long sleep); a nonexistent local time (spring forward) runs at the
next valid minute and an ambiguous one (fall back) runs once, at the first occurrence. Each run
fills a slot named by the local date of the scheduled time it serves (`YYYY-MM-DD`), and age is
measured from the manifest's `created_at`, not the name. Lock: the whole pipeline, and the
drill, hold `pg_try_advisory_lock(<constant>)` on the owner connection (it works across
containers and releases on a crash; a file lock on the virtiofs-mounted drive is not reliable
across containers); a second run (for example `make backup-now` during the 03:30 run) exits "a
backup is already running" and writes no row, and prune never runs while a drill reads.
`make backup-now` and `make backup-drill` use `docker compose --profile backup run --rm backup
…`, so they work whether or not the loop is running. At most one
`target_missing` row is written per slot, so restarts don't count as missed nights. Catch-up and space estimates read the backup directories
on the target (the truth after a drive swap); `/health` reads `backup_run` rows. At start the
loop catches up when the newest backup directory with a manifest is over 24 h old. If the current
slot's directory already holds a `manifest.json`, the run is skipped and no row is written.
Only the nightly loop and the drill write `backup_run` rows; a manual `kerp backup` does not.
Run order: target guard → advisory lock → pre-prune (down to `BACKUP_KEEP - 1` good directories, always
keeping at least one) → space check → `kerp backup` into the slot's directory → verify (the manifest
parses, `db.dump`'s size and hash match it, `pg_restore --list db.dump` reads the archive's
table of contents, and the copied file count matches the manifest) → prune. A directory that fails verify is renamed
`<date>.bad` (outside the date pattern, kept for inspection, never counted as ok). Prune
considers only directories whose
names match `^\d{4}-\d{2}-\d{2}$`: it keeps the newest `BACKUP_KEEP` that hold a
`manifest.json` and deletes date-named ones without one (a failed run: `backup()` creates the
directory before `pg_dump`, `backup.py:109`). It never touches the marker or any other entry
(for example `.Spotlight-V100`, `.Trashes`).
Target guard: a run writes only when the mounted target holds the marker file
`.kerp-backup-target` (created once by hand; `docs/operations.md` describes it with a placeholder
path, never the real drive name). It still matters when the drive is mounted but the backup
folder on it is missing (Docker then creates an empty folder on the drive) or another drive is
mounted under the same name. A running container does not see a drive unplugged and re-plugged
under it. Without the marker the run records
`failed` ("backup drive not mounted") and writes nothing, and the check's summary says
"backup drive not mounted: see docs/operations.md". `docs/operations.md` gives the recovery:
re-plug the drive, then `make up` (or `docker compose --profile backup up -d backup`). The UI says it in a
sentence ("Plug in the backup drive, then run make up on the host") with the doc as a
secondary pointer. Provisional d7: when `backup` is degraded for any reason other than "not set
up", the inbox gains a "Backups" row with that reason and the one-line recovery step, under the
inbox rule; it clears when a backup succeeds. Space check: free
space must be at least the newest backup directory's size plus 10%, or on the first run the
database size (`pg_database_size`) plus receipt and photo bytes under `/data`, plus 10% (each
backup is a full copy of receipts and photos, so the drive needs about `BACKUP_KEEP + 1` times
their size; `docs/operations.md` states the multiplier);
otherwise `failed` before writing.

1.2 Record each run. Each backup and drill inserts one `backup_run` row when it ends (kind
backup|drill, started_at, finished_at, status ok|failed, path basename, counts, bytes, error).
Insert-only: the table joins `APPEND_ONLY` in `core/grants.py` (with the trigger, like the other
facts). A migration adds it, reversible, with an index on `(kind, finished_at DESC)` for the
health check.
Secrets: `pg_dump` and `pg_restore` (backup, restore and drill) receive the connection without the
password and the password through `PGPASSWORD` in the subprocess environment, never on the
command line; today the DSN with its password is an argument (`backup.py:111`) and `check=True`
puts the whole command line into the raised error. Both calls use `check=False`; a non-zero exit
raises `ApiError(500, "backup_dump_failed" | "restore_failed", …)` carrying the last 500
characters of stderr with any URL credentials redacted. A test asserts no part of the database
URL appears in `backup_run.error`, the health summary, the inbox row or the logs.
Codes: `backup_run` gains `code` (`ok`, `target_missing`, `insufficient_space`,
`dump_failed`, `verify_failed`, `drill_failed`, `unexpected`), each anchored in
`docs/operations.md#<code>`; the two-missed-nights rule and the UI sentence key on `code`, never
on message text.
Loop robustness: every pass catches any exception, records `failed` with code `unexpected` and
the exception class, and logs a compact trace to stdout (`docker compose logs backup`) with `PGPASSWORD` and any URL
credentials scrubbed; the
service sets `restart: unless-stopped`. Space failure message: "needs <n> GB, <m> GB free on the
backup drive", fix "free space on the backup drive or lower BACKUP_KEEP". At most one
`<date>.bad` directory is kept (an older one is deleted when a new one appears) and its presence
is named in the backup check's summary.
Run now: `kerp backup-nightly --once` (wrapped as `make backup-now`) runs the full pipeline once
(guard, space, backup, verify, prune, row) and exits non-zero on failure; "no backup directory
with a manifest at all" also triggers the start-up catch-up. `make backup-now` and
`make backup-drill` first check that the api image exists and otherwise print "run `make up`
first". Both carry `##` help lines naming the backup drive and built image they need.
Counts consistency: `backup()` opens its own owner-role connection (`MIGRATION_DATABASE_URL`, as
`_as_owner` does) and on it a REPEATABLE READ transaction first, keeps it open across the
blocking `pg_dump` call, exports its snapshot
(`pg_export_snapshot()`), takes `table_counts` and `database_revision` inside it, runs
`pg_dump --snapshot=<id>` through `asyncio.create_subprocess_exec` (with
`idle_in_transaction_session_timeout = 0` on that connection), and commits only after `pg_dump`
returns. Files: inside that same transaction `backup()` reads every file path the snapshot's
rows reference (receipt `image_path`, product photo originals and masks) and copies exactly
those; a referenced file that is missing fails the run with `verify_failed`. A walk of the
folders is not enough: the receipt strip and photo jobs delete the old file after committing
the new path (`receipt_strip.py:159`, `product_photos.py:536`), so a walked copy can miss a file
a snapshot row still points at. Test: strip a receipt between `pg_dump` and the copy; the backup
holds the referenced file or fails, so the drill's count
comparison cannot fail on a healthy backup taken while the worker writes.

1.3 System checks. `/health` gains two checks, following `check_lookup_helper`'s pattern. Neither
can be `failed`: both are optional to running the app, and a failed check turns `/health` into a
503 (`api/health.py:16`), which would break readiness loops. Their worst state is degraded.

- `backup`, from `kind = 'backup'` rows only, first matching rule wins: `BACKUP_ENABLED` false →
  ok, "not set up"; the latest row is `target_missing` and the row before it is not, with an ok
  backup under 36 h before it → ok, "drive not mounted last night"; no ok run in the last 7 d
  (including never) → degraded, "no backup for <n>
  days" or "no backup yet"; latest backup run failed → degraded with its reason; newest ok under
  36 h → ok; newest ok 36 h–7 d → degraded. Summary "last backup <relative time>, <size>" when
  one exists; the latest drill's date and result are appended and never change the status.
- `disk`: free bytes of the filesystem holding `/data` (receipts and photos), from
  `shutil.disk_usage`; degraded under `DISK_WARN_GB`, summary "<n> GB free on the receipts
  disk". It does not see Docker's VM disk where the database volume lives, so its summary also
  carries the database size (`pg_database_size`), and `docs/operations.md` names the VM disk as
  a known blind spot with how to check it. The check must not start amber: before Part 1 deploys,
  the household either frees space (host disk plan) or sets `DISK_WARN_GB` below current free
  space with the reason written in `.env`, so amber keeps meaning "look now".
- Drive unplugged: one missed slot (latest row `target_missing`, the one before not) keeps
  `backup` ok with summary "drive not mounted last night"; two consecutive `kind = 'backup'` rows
  with `target_missing` turn it degraded, and an ok row resets the count. With the service not
  started at all (drive away at deploy or for a while), no rows arrive and the age rules apply:
  the check turns amber after 36 h and the Backups row (d7) appears. That is intended (days
  without a backup are a fact worth showing); `docs/operations.md` says a drive left unplugged shows amber and
  clears after the first backup on return.
A database error or a missing `backup_run` table (before the migration) gives degraded, "backup
status unavailable" with the exception class in `detail` (`UndefinedTable` → "run kerp migrate";
a connection error → "wait for the database") (unlike `check_lookup_helper`, which fails). The
`disk` degraded summary ends "free space, or lower DISK_WARN_GB". The thresholds (36 h, 7 d, two
missed nights) are constants written down in `docs/operations.md`. A failed nightly run is not
retried until the next night (or a restart's catch-up), noted in `docs/operations.md`.
Both show under Status on Settings → System. Anonymous `/health` stays `{"status"}` only; a test
asserts it answers 200 with backups not set up and with no backup for 8 days.

1.4 Restore drill. `make backup-drill` starts a throwaway `drill-db` service (profile `backup`,
image `postgis/postgis:16-3.5`, data directory on the backup drive under `/backups/.drill-pgdata`,
never on Docker's VM disk where the household database lives) and runs `docker compose
--profile backup run --rm backup kerp backup-drill [--from DIR]` against it, then stops
`drill-db` and deletes its data directory in a `finally` step, so a crashed drill leaves
nothing behind. It picks the given directory or the newest one holding a `manifest.json` and
restores that backup's `db.dump` into `kerp_drill` on `drill-db`, compares its table
counts with the manifest, verifies every receipt and photo file's hash in place on the backup
drive, checks that the restored database's revision equals the code's Alembic head (or reports
the gap), applies `core/grants.py` to `kerp_drill` (the dump is restored without privileges) and
runs one smoke query as the runtime role through a session factory built for `kerp_drill`
(PostGIS restores because the owner role is the Postgres superuser; documented), prints a
pass/fail line, and drops the database. On failure it prints each table whose count differs
(expected, actual), each file whose hash differs and how many, the revision gap, and the smoke
query's exception class; a revision gap is a failure (exit 1) because a restore would need a
migration first. It never copies files: `kerp restore`
writes into the deployment's own `RECEIPTS_PATH`/`MEDIA_PATH` (`backup.py` restore), and a
copy elsewhere could fill a near-full internal disk. This needs a verify-only path in
`services/backup.py` (`verify_backup(src, dsn)`: restore the dump to the given database, compare
counts, hash files in place) that the full restore does not use. Monthly cadence is a
documented habit in `docs/operations.md` (new). That document is copy-paste complete: the setup
block (the `.env` lines, `touch "$BACKUP_PATH/.kerp-backup-target"` with a placeholder path,
`make up` then `make backup-now`), how to confirm it worked (the System
summary text to expect, `docker compose logs backup`), a troubleshooting table keyed by each
`code` (cause, fix, restart or wait), and example passing and failing drill output.
`.env.example` gives each setting's unit and format (`BACKUP_AT` HH:MM in `HOUSEHOLD_TIMEZONE`,
`DISK_WARN_GB` in GB), and CLAUDE.md's Commands block gains `make backup-now` and
`make backup-drill`. That document also says the target should be an
encrypted APFS volume (backups hold receipt photographs), lists what a restore needs that
`backup()` does not capture (`.env` secrets, `data/plugins/`, the private helper's state), and
notes that one drive beside the host does not protect against theft or fire (off-site copy is
d3, off by default). With backups disabled, a target without the
marker, or no directory holding a manifest, the drill prints why, exits non-zero and records
nothing. The last drill's date is recorded as a
`backup_run` row of kind `drill` and shown in the backup check's summary.

1.5 Model server outage where it matters. On the Receipts page, once `/health` has answered and
reports `model_server` as degraded or failed (not while loading; a model server that isn't
configured shows nothing), an inline `info` Alert says: "The model server isn't answering.
Receipts you upload will wait and be read when it's back." No new endpoint: reuse `useHealth`.

### Part 2: Make flyer deals reach Home

Sequencing (gate decision uc1b, 2026-12-26): demand is tested before the one-tap machinery is
built. Part 2 runs in three steps:

- **2.0 Demand test (no product code).** (a) A private decision board lists the household's top
  30 ingredients by purchase count and recency (from committed purchase lines, read-only), each
  with a tick to watch; the ticked ones are applied with the existing ingredient PATCH (`watch`),
  so the existing inbox flyer row and model ranking start working for them from the next flyer
  read. (b) A read-only measurement on the household: of the current suggested groups, how many
  would have a regular price at the offer's location (`_regular`), so a saving is computable.
  Both run from throwaway scripts against the household API and database, nothing committed.
  Result recorded in the plan before step 2B.
- **2A gate:** 2A is built only if 2.0(b) shows at least 5 priced groups per ad week;
  otherwise the card would never render and the use check would read "nothing to see" as
  rejection. The result goes in the plan.
- **2A (one PR, after 1–2 ad weeks of 2.0).** 2.1–2.3 as written, and the Home card of 2.4 in a
  savings-first form: rows only with a known saving, and the row's action is "Confirm in the
  queue" (the "Pick another" deep link, renamed, carrying `&from=deals`; the queue then passes
  `source: "deals"` to `decide`, which records resolution `person_deals` instead of `person`, so
  the use check counts only card-led confirmations; 2B's Undo rules accept either value), with no one-tap confirm and no Undo; Watch and
  Add to list stay. 2.5 as written.
- **2B (one PR, only if the 2.6 use check passes).** The one-tap "That's it", inline
  "Linked · Undo", `POST /flyer-offers/undo`, `decide(source="deals")` and every Undo rule in
  2.4. If the use check fails, 2B is not built and 2A's card is reconsidered.

2.1 Keep the match that made an offer relevant. A new `flyer_relevance.matches(...)` returns,
per name, `(kind, target_type product|ingredient, target_id)`. At read time it takes the first
kind that matches in `relevance()`'s order after an alias (watched, purchased, recipe, list), so
for the same inputs it gives the same kind as `relevance()`; within that kind the highest strict word similarity wins,
then a product over an ingredient, then the most-bought, then the lowest id. `relevance()`
keeps its current return for its callers. The match is stored on the offer's
`flyer_offer_link.suggestions` (the mutable decision row that already holds suggestions, within
`DECISION_ONLY`), not on `flyer_offer`, which is append-only with a trigger (`core/grants.py`
APPEND_ONLY); no migration (`resolution` is an unconstrained string). A worker pass
`resuggest_once`, placed before `rank_once` in the worker chain, re-suggests current suggested
links whose resolution is `none` or `similar`, recomputing matches at pass time with the offer
location's `home_base_id`. It sets resolution to `relevance` when a match gives a suggestion
(kept ahead of any similar ones) and otherwise to `none_checked` (from `none`) or
`similar_checked` (from `similar`), so a second pass does nothing; `suggestions` stays a pure
list of `OfferSuggestion`. It locks the group's links with the same `FOR UPDATE` and re-check
as `_group_links`, so a person's decision at the same moment stands. It logs counts per pass
(checked, suggested, unchanged); a group that raises is logged with its vendor and name and
skipped, and the pass continues. The pass matches only
within the offer's stored `relevance` kind (passed in): when that kind no longer matches at
pass time (new purchases, a changed list, the 365-day window), it adds no relevance suggestion.
A relevance suggestion from an ingredient match is a guess (the household's usual product of
that ingredient, which may differ from the offer's variety); the card labels it "usually
<product>".

2.2 Suggest from that match. `_suggest` order becomes alias, fuzzy alias, relevance, similar. The
read-time path and `resuggest_once` call the same `matches()` with the same kitchen and the same
`now`, and a test asserts one fixture yields identical suggestions through both.
The relevance suggestion is the matched product, or for an ingredient match the household's
most-bought product of that ingredient at that vendor (else at any vendor), else none. Its
schema: `OfferSuggestion.kind` gains `"relevance"`, plus `ingredient_id` and `ingredient_name`
(nullable), mirrored in `frontend/src/api/flyerOffers.ts`. The label is the product's name and
size, with the ingredient alongside. `rank_once`'s own SQL (`flyer_offers.py:166`, today `IN ('similar', 'none')`) and its
`_group_links` call both take the rungs `('similar', 'similar_checked', 'none', 'none_checked', 'relevance')` for watched offers, so watched offers
still get model ranking. `resolution` is `String(16)`: the longest new value
(`similar_checked`, 15) fits, with no margin, so the migration-free plan adds a test that every
resolution value fits, and resolution literals in the frontend, the #500 V5 query and stats
queries are grepped and updated in the same PR.
Target: under half of queue groups with no suggestion (today 108 of 123), re-measured on the
household after deploy.

2.3 Deals endpoint. Watched offers are excluded in the endpoint (so `limit` and `total` are
right); test it. `GET /flyer-offers/deals?home_base_id=&limit=20` (`limit` 1–50, else 422; an
unknown `home_base_id` answers 404 `not_found`; errors use the project envelope
`{"error":{code,message,details}}`, as `/undo` does) (schemas `DealsOut` with
`items` and `total`, test per case) returns current suggested groups whose first suggestion has
a product and is of kind `fuzzy` or `relevance` (`llm` is excluded: the model ranks only
watched offers, which the card excludes), scoped to the kitchen like
`current_offers`. Catalog-shortlist (`similar`) and model (`llm`) guesses stay in the queue only: on Home a weak
guess sorted by saving would invite a wrong one-tap link. Each item: vendor, printed name,
name_norm, the suggestion, the group's cheapest current offer across its locations (price,
basis, valid_to, location names), `saving` and `estimate`. Pricing treats the offer as the
suggested product: an offer with no size counts as one pack of it, and `estimate` is true then
(as `StandIn.estimate` does). Saving = (regular price per canonical unit − offer price per
canonical unit) × the product's pack quantity, in the household currency, where the regular
price is `_regular` at the offer's location, the same baseline percent-off pricing already
uses (`flyer_reads.py`). For a by-weight product (no pack quantity) the saving is per one
display unit (per lb under US display units, per kg otherwise) and shown "save $X/lb". A saving
of zero or less counts as no saving. `saving` and the offer price are Decimals serialized as
strings (non-negotiable 1); the sign test uses the unrounded value and rounding to cents happens
only for display. Shown as "save $X", with "about" when `estimate` or when the suggestion is a guess (an
ingredient match or a fuzzy alias).
Building `/deals` needs new plumbing: the pricing row carries the suggested `product_id` and the
offer's `location_id` into `_regular`/`_priced`. With few recent purchases, most groups are
expected unpriced at first. Offers from a source with `require_confirmation` are excluded (their
reading isn't trusted, spec 18). Groups with no saving (no regular price, a basis that can't be
priced, or a saving of zero or less) sort after priced ones; priced ones
sort by saving descending; ties and unpriced ones by soonest `valid_to`, then printed name.

2.4 One-tap confirm on Home. A "Deals to check" section sits in Home's right column directly
above `OffersCard` ("This week's offers"), so a deal moves from "to check" to "confirmed" in one
place; below `lg` the grid is one column, so it follows "Needs you" and never pushes the inbox
down. Same `plan` gate and kitchen scope as `OffersCard` (`HomePage.tsx:121-122`), and like it a
sectioned list, not a Card. It excludes watched offers, which already reach the inbox's flyer row,
so no group appears in both. It is shown only when at least one returned row has a saving
(provisional d6); unpriced rows then follow priced ones. It asks for 20 items, drops skipped ones
and shows the first 5. Row anatomy (one row per group, store on the row, no store grouping):

- line 1: printed name (clamped to 2 lines) and the offer price, right-aligned, tabular figures;
- line 2: suggested product name and size, then a neutral reason caption from the match kind
  ("you buy this", "in your recipes", "on your list"; an ingredient match reads "usually
  <product>");
- line 3: the saving in olive (`text-green-800`/`dark:text-green-200`) when known, the store,
  and "through <date>"; an unpriced row shows no saving and nothing in its place.
Actions per row: "That's it" is the only primary (blue) button; "Pick another" (goes to the
queue) and "Skip" are quiet text buttons; "Watch <ingredient>" and "Add to list" sit in a "More"
disclosure on the row. All targets are at least 44px below 1024px; at 375px the buttons wrap
under line 3 with "That's it" first.
- "That's it": calls `decide` with the first suggestion; the row stays in place and turns into
  "Linked to <product> · Undo" (inline, `role="status"`) until the next visit's refetch, so
  consecutive confirms each keep their own Undo. If `decide` answers 404, the row reads "That
  offer was already decided" and leaves on the next refetch. Rows are removed only locally;
  nothing reorders under the user's thumb.
- "Pick another": opens `/shop/offers/match?vendor=<id>&name=<name_norm>`; the queue page reads
  these params, expands the "Other offers" section when the group is in it, focuses the group's
  heading and gives it a brief neutral highlight; when the group is gone it shows an `info` Alert
  "That offer is no longer waiting." above the queue (new; tested).
- "Skip": hides the group for its ad week on this device only (written in `11`). The key is
  vendor id, name_norm and the ISO ad week (stable when another store's offer becomes cheapest), kept in
  localStorage inside try/catch; with storage unavailable, Skip hides it for the session.
- "Watch <ingredient>" changes in place to "Watching from next week" (no Notice); a failure shows
  inline with retry.
- "Add to list" adds one pack of the suggested product and changes in place to "On the list"
  (the same semantics as `AddToListPanel`); a failure shows inline with retry, as Watch does.
"See all <total>" sits under the rows; when every returned group is skipped it shows alone.
The section is hidden while loading and when no row is priced; on error it shows an error Alert,
as `OffersCard` does. After Undo, the group returns to the card on the next refetch.
Why a card and not an inbox row (recorded in the spec 18 F-ruling): these are optional savings,
not work the system can't finish; F13 keeps unwatched offers out of "Needs you", and the card
keeps them out of it too.
Undo copy when the API answers 409: "Can't undo: that offer changed since." with a link to the
queue. Undo: a new `POST /flyer-offers/undo` (request `OfferUndo`: vendor_id, name_norm, decided_at;
response `OfferUndone`: undone count). The Deals filter excludes `alias` suggestions and
`require_confirmation` sources, so a confirm from Home normally creates the alias; `decide`'s
response gains `decided_at` and `alias_created`. Undo applies only to links with
status `confirmed`, resolution `person`, the caller as `decided_by` and that `decided_at`: it
sets them back to `suggested`, clears `product_id`, `decided_by` and `decided_at` (NULL) and sets
`size_inherited` false, and re-derives resolution from `suggestions[0].kind` (fuzzy → fuzzy,
llm → ranked, relevance → relevance, similar → similar_checked, empty → none_checked). Links of
that vendor and name that the new alias linked meanwhile (status `auto`, resolution `alias`,
that product) are reset the same way. It deletes the vendor's
`flyer_alias` for that name only when that decision created it: `decide` passes its own `now`
to `upsert_flyer_alias`, which sets `created_at` to it on insert, so Undo deletes the alias when
`created_at` equals `decided_at`, `confirmed_count` is 1 and it points at the links' product;
otherwise it answers 409 and changes nothing. To keep every Home confirm fully reversible,
`decide` called from the Deals card (`source: "deals"`) refuses with 409 `alias_exists` when an
alias for that name already exists (it would re-point or count up an alias Undo could not
restore); the card then shows "Pick another" for that row. Undo also requires the alias's
`confirmed_count` to still be 1 (a later human decision on the same name is
`later_decision`). Not `last_seen_at`: `resolve_offers` sets that on every offer an
alias links automatically (`flyer_offers.py:98`) without touching
`confirmed_count`, so requiring it to equal `decided_at` would refuse Undo after
exactly the automatic link this section says Undo should reset. Only
`upsert_flyer_alias` raises the count, and only for a person's decision, so that
is the field that distinguishes one. Undo locks the
`flyer_alias` row (`SELECT … FOR UPDATE`) and the worker's alias-apply path takes the same lock
and re-checks the alias, so no auto link is committed from an alias Undo has deleted; reset auto
links are limited to current offers linked at or after `decided_at`. Undo applies to current
offers only. Tests: the `decided_at` round trip keeps microseconds and offset; `inherit_sizes`
writes nothing besides `size_inherited` (a regression guard for Undo). Every 409 is code `undo_conflict` with
`details.reason` one of `changed_since`, `later_decision`, `alias_not_created_here`; no matching
links answers 404 `not_found`; undo runs in one transaction with no side effects on any non-2xx
answer. Undo after a later decision on the same group answers 409. Tested so that a wrong
one-tap confirm never keeps linking future weeks.

New endpoints use a session (`CurrentUser`), like the existing flyer-offer routes; no token
scope reaches them.
Spec documents: Part 2's PR amends spec 18 (an F-ruling beside F13: Home asks about unwatched
offers that carry a fuzzy or relevance suggestion; U-criteria for `/flyer-offers/deals`
and `/flyer-offers/undo`), `11` (a UI-9.x criterion for the card and the queue deep link) and
`10` (Home's layout), as CLAUDE.md requires for a spec divergence.

2.5 Watch from the deal. Each row in the queue and the Home card offers "Watch <ingredient>"
when the suggestion carries one (PATCH the ingredient's `watch`, already supported). Relevance
is stored when a flyer is read, so watching takes effect from the next weekly read; the button
changes in place to "Watching from next week" (2.4).

2.6 Use check and the 2W gate. The use check runs on step 2A: two ad weeks counted from the
household's first committed purchase after 2A deploys (so a quiet period doesn't fill the window), count card-led confirmations
as **distinct decisions** -- separate `(vendor_id, name_norm, decided_at)` triples among
links with resolution `person_deals` and status `confirmed`, not the link rows
themselves. One `decide` call confirms every current offer in the vendor/name
group, so a group carried by five stores would otherwise produce five
"confirmations" from one press and clear a five-confirmation gate on its own.
Under 5 in those two weeks
means the card isn't being used: the user decides at that check whether the card stays, and
Part 3's card-related item (3.1 on Deals rows) waits for that answer; 3.1 on the product page and
3.2 ship regardless. A low
count during a quiet period is re-measured, not read as rejection. Four ad
weeks after deploy, re-run issue #500's V5 check. The gate is unchanged.

### Part 3: Small ways into the list

3.1 "Add to list" on the product page as a secondary action, never the header's primary (product
item, reusing `useAddItem`) and on each deal in
"This week's offers" (adds that linked product). On "Deals to check" rows it adds the suggested
product as a product item without confirming the deal (adding to the list is not a link
decision).

3.2 Home's header description line (today `useInboxSummary()`'s text) gains the open list's
unchecked count when above zero, after the inbox text with " · " ("2 things need you · 3 on the
list"), or alone when the inbox text is empty; only the list fragment is a link, with
`tapTarget` below 1024px, and both fragments use singular and plural forms ("1 thing needs you",
"1 on the list"). Desktop already shows
`ShoppingListPanel` on Home, so this mainly serves phones and tablets.

3.3 No change to the list's empty state or the Plan nav (both already name the ways in).

### Testing

- Backend: backup scheduler picks the next run time and prunes to `BACKUP_KEEP` (unit, with a
  fake clock and tmp dirs); a missing target records `failed`; `backup` and `disk` checks at each
  threshold; relevance returns the matched id; `_suggest` orders alias, fuzzy, relevance, similar;
  `resuggest_once` fills empty suggestions, marks `none_checked`, does nothing on a second pass
  and leaves decided links alone; `rank_once` still picks watched offers with a relevance
  suggestion; target guard refuses a directory without the marker and a too-small target
  (first run and later); prune deletes manifest-less directories and keeps 7 good ones; a
  same-day manifest skips without a failure; catch-up at start after 24 h; `verify_backup`
  passes on a good backup, fails on a changed file, and never writes under
  `RECEIPTS_PATH`/`MEDIA_PATH`; manifest counts match the dump under concurrent inserts;
  `backup` check states (not set up → ok, anonymous 200; never run → degraded; 36 h; 7 d;
  drill rows ignored for status); deals endpoint ordering, cross-location cheapest, no-price
  groups last, kitchen scope; undo restores links and deletes the alias it created (else 409); migration
  up/down for `backup_run`; append-only grants and trigger for `backup_run`; `docker compose
  config` with `BACKUP_PATH` unset in CI.
- Frontend: Receipts outage alert shows only for degraded or failed after `/health` answers; Deals to check renders,
  confirms, undoes, hides on Skip (and with storage unavailable), hides when empty and on
  loading, shows an error; queue deep link focuses the group; Watch shows its next-week note;
  Add to list on product page and on both cards; list count on Home.
- Round 2 additions: prune ignores non-date entries and the marker; the backup service reads
  `/data` read-only; every new setting reaches the containers (`make check-compose-env`);
  `backup` and `disk` checks never report failed (anonymous 200 after 8 days without a backup);
  check precedence; catch-up from target directories; `matches()` agrees with `relevance()`'s
  kind; `resuggest_once` handles `similar` groups; deals exclude `similar` suggestions, price a
  size-less offer as one pack with `estimate`, return `total`, compute saving from `_regular`
  at the offer's location; decide 404 from the card shows the inline "already decided" row; undo resets only
  that decision's links, clears `size_inherited`, deletes a created alias, answers 409 otherwise;
  stale queue deep link shows its Alert.
- Round 3 additions: merged e2e/demo configs run no backup service, bind no `./data`, disable
  backups (check in `make check`); `resuggest_once` sets `similar_checked`, keeps `suggestions` a
  valid list (queue response validates), skips groups a person decides concurrently, adds nothing
  when the stored kind no longer matches; saving ≤ 0 counts as unpriced; by-weight saving per
  display unit; `require_confirmation` sources excluded from deals; undo re-derives resolution
  from the first suggestion's kind and resets alias-made `auto` links; backup check degraded on a
  database error or missing table; drill exits non-zero with no backups; Home description line
  joins inbox text and list count.
- DX additions: no database URL or password in `backup_run.error`, summaries, inbox row or logs
  after a failing `pg_dump`/`pg_restore` (CAP4); `PGPASSWORD` used, DSN passwordless; stderr tail
  kept and redacted; `code` set for each failure; loop survives an exception and logs it;
  `make backup-now` writes a row and exits non-zero on failure; image-missing message; drill
  `--from`, failure output and exit codes; at most one `.bad`; `/deals` limit bounds and unknown
  kitchen 404; undo 409 reasons and atomicity; Add to list inline retry; resuggest skips a failing
  group.
- Eng additions: one `target_missing` row → ok, two → degraded, an ok between resets (H1); a full
  drive with `BACKUP_KEEP` lowered succeeds via pre-prune (H3); `make up` with the drive absent
  still brings the app up (checked on the host); Deals `decide` refuses an existing alias, Undo
  refuses after a count-up (H4); Undo vs a worker alias-apply in two sessions (M1); overlapping
  `make backup-now` exits without a row (M2); spring-forward, fall-back and local-date slot
  naming (M3); drill smoke query as the runtime role on `kerp_drill` (M5); `saving` Decimal
  strings and unrounded sign test (M7); identical suggestions from read time and resuggest (M8);
  trace logs carry no `PGPASSWORD`.
- Sequencing (uc1b): 2A ships the card without one-tap confirm or Undo (its action deep-links to
  the queue; test that the Deals card itself calls neither `/undo` nor `decide`,
  while the queue's own `decide(source="deals")` stays -- 2.6 needs it to record
  `person_deals`, so forbidding it everywhere in 2A would forbid the very
  measurement 2B is gated on); Undo, 409
  reasons, alias locking and race tests belong to 2B; 2.0 scripts are read-only except the
  ingredient `watch` PATCH the user ticks.
- Re-review additions: a receipt stripped between `pg_dump` and copy is still in the backup or
  the run fails (H1); the drill runs on `drill-db` with data on the backup drive and cleans up
  on a crash (H2); advisory lock across `run` and the loop, drill vs prune (M1, M2);
  `pg_restore --list` fails on a truncated dump (M3); `rank_once` SQL picks up the new rungs and
  every resolution fits 16 characters (M5); `person_deals` recorded only from the card's deep
  link (M6); `/deals` excludes watched offers server-side (M8); Skip key by ISO ad week (L3).
- Design additions: card in the right column above "This week's offers" (after "Needs you" on a
  phone); watched offers excluded; hidden until a priced row exists; row anatomy and reason
  caption; only "That's it" blue; "More" disclosure; inline "Linked · Undo" per row and its 409
  copy; local row removal; "Pick another" deep link expands "Other offers" and focuses the
  heading; Watch and Add to list change in place; all-skipped shows "See all" alone; Receipts
  Alert only for degraded or failed after `/health` answers; product-page Add to list is
  secondary; header list link has a 44px target and plural forms; backup inbox row (if d7).
- Verify skill run against a throwaway database with synthetic flyer data; no household data in
  fixtures (SECURITY.md synthetic rules; invented vendors).

### Delivery

PRs, in order: Part 1 (independent; can start now), then step 2.0 (no PR) alongside it, then
Part 2A after 1–2 ad weeks of 2.0, then Part 2B only if the 2.6 use check passes. Part 3: 3.1 on
the product page and 3.2 may ship any time after 2A; 3.1 on Deals rows ships with 2A ("Add to
list" adds the suggested product and needs no confirm). Each deploys with `make up` (with the backup drive mounted for Part 1's first start). Part 1 also needs, in the household `.env`: `BACKUP_PATH`,
`BACKUP_ENABLED=true`, and either freed disk space or `DISK_WARN_GB` below current free space
with the reason; plus the marker file on the drive, then `make up` and `make backup-now`.
