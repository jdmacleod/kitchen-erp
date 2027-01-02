# Operations: backups, the restore drill, and disk

Everything here is about one thing: not losing the household's receipts, photos
and price history. The application can rebuild every derivation; it cannot
rebuild a receipt photograph.

Backups are **off by default**. A deployment with no backup drive comes up
normally and says "not set up" on Settings → System. Nothing in this document is
needed to run the application; all of it is needed to survive a disk failure.

## What a backup holds, and what it does not

`kerp backup` writes, into one directory:

- `db.dump` — the whole database, `pg_dump` custom format, without owners or
  privileges;
- `receipts/` — every receipt image the database still points at;
- `media/` — every product photo original and mask (`derived/` is rebuildable
  with `kerp images rebuild`, so it is left out);
- `manifest.json` — a hash and byte count for every file, the table counts, and
  the migration revision the dump was taken at.

**It does not hold:** your `.env` (which has the database passwords), the private
retailer adapters under `data/plugins/`, the products helper's own state, or the
map tiles. Keep `.env` somewhere else — a restore needs it, and a backup
deliberately does not carry your secrets to a drive that leaves the house.

**One drive beside the host is not disaster recovery.** It survives a disk
failure. It does not survive theft, fire or flood. An off-site copy is a
separate decision and is off by default.

**The drive should be an encrypted APFS volume.** Backups hold receipt
photographs, which are personal data under `SECURITY.md`.

## Setting it up

Once, on the host. Replace the path with your own mount point.

```sh
# 1. The drive, and the marker that says this really is the backup target.
#    Without this file a run records "backup drive not mounted" and writes
#    nothing -- that is what protects you when the drive is unplugged but the
#    folder still exists, or when a different drive is mounted in its place.
touch "/Volumes/YOUR-BACKUP-DRIVE/kitchen-erp/.kerp-backup-target"

# 2. In .env:
#      BACKUP_ENABLED=true
#      BACKUP_PATH=/Volumes/YOUR-BACKUP-DRIVE/kitchen-erp
#      BACKUP_AT=03:30          # HH:MM in HOUSEHOLD_TIMEZONE
#      BACKUP_KEEP=7            # good nightly backups kept
#      BACKUP_KEEP_MONTHLY=3    # and the last one of each of this many past months
#      DISK_WARN_GB=5           # free space under which `disk` turns amber

# 3. Deploy. `make up` is the only supported path: a bare `docker compose down`
#    or `up --remove-orphans` can stop the profiled backup service.
make up

# 4. Prove it works, now, rather than finding out at 03:30.
make backup-now
make backup-drill
```

**How much room the drive needs.** Each backup is a full copy of the database
plus every receipt and photo — nothing is incremental. Budget about
`BACKUP_KEEP + BACKUP_KEEP_MONTHLY + 1` times the size of one backup: with the
defaults, seven nights and three months, about eleven times. `make backup-now` prints the size it wrote.

**After unplugging and reconnecting the drive.** A running container keeps the
mount it started with, so it cannot see a drive that was pulled out and put back
— the backup service has to be recreated, not merely started. `make up` does
that (`--force-recreate`), which is why the recovery step everywhere says to run
it rather than `docker compose up -d`.

**Confirming it worked.** Settings → System should read something like
`last backup 12 min ago, 1.4 GB; 7 nightly and 3 monthly kept, oldest 2026-09-30`.
The counts are as of that backup. `docker compose logs backup` shows one line
per pass. If the drive was away at deploy, `make up` prints
`Backups not started: backup drive not mounted` and carries on — that is
deliberate, an unplugged drive must never fail a deploy.

## What runs each night

At `BACKUP_AT` in `HOUSEHOLD_TIMEZONE`, in this order:

1. **Target guard** — the marker file must be on the mounted target.
2. **Lock** — `pg_try_advisory_lock`, so `make backup-now` during the nightly run
   exits rather than two runs writing one directory.
3. **Pre-prune** — down to `BACKUP_KEEP - 1` good backups, never below one. This
   is why a full drive can still take tonight's backup.
4. **Space check** — the newest backup's size plus a tenth must be free (on the
   first run, the database plus receipts and photos plus a tenth).
5. **Backup** into a directory named for the night it serves (`2026-12-27`); a run
   before `BACKUP_AT` serves the night before. The dump and the counts come from
   one database snapshot, and a file that snapshot refers to but that is missing
   from the disk fails the run.
6. **Verify** — the manifest parses, the dump's size and hash match it,
   `pg_restore --list` reads the archive, and the file count matches.
7. **Prune** to `BACKUP_KEEP`.

**Monthly backups.** Both prunes leave the newest good backup of each of the last
`BACKUP_KEEP_MONTHLY` calendar months (three by default, in `HOUSEHOLD_TIMEZONE`),
so a mistake noticed weeks later still has a backup from before it. They are the
nights' own directories, not second copies. While a month still has several, each
run checks the newest against its manifest, and keeps the next one if it does not
match. A month with no good backup is
skipped, and no older month is kept in its place. They are never deleted to make
room: a drive that is too full fails the run with `insufficient_space`. Lowering
the setting deletes the extra ones on the next run; `0` keeps none.

A directory that fails verify is renamed `<date>.bad` and kept for inspection;
only one is kept. Pruning only ever touches directories named `YYYY-MM-DD`, so
the marker, a `.bad` and anything the operating system leaves on the drive are
safe.

**Clock changes.** A `BACKUP_AT` that does not exist on a spring-forward night
runs at the next minute that does. One that happens twice on a fall-back night
runs once, at the first occurrence.

**A run that is cut short** after writing its files is finished by the next one,
or by the service's own restart: the backup is checked again and recorded, or set
aside as `.bad` and made again.

**A failed night is not retried until the next night**, or until the service
restarts: on start-up, a newest backup over 24 hours old triggers a catch-up run.

## Checking a restore actually works

Monthly is a good habit. `make backup-drill` starts a throwaway database server
whose data lives on the backup drive, restores the newest backup into it, and
checks four things a hash cannot:

- every table's row count against the manifest;
- every receipt and photo hashed **in place on the drive** — files are never
  copied back, so a drill cannot fill the internal disk;
- the restored migration revision against this build's head;
- that the runtime role can read the result once `core/grants.py` is re-applied.

The dump carries no privileges, so a restore without grants looks perfect to the
owner and is useless to the application. That is the step most worth checking and
the least likely to be noticed.

Afterwards the server is removed and its data directory deleted, whatever
happened, so a crashed drill leaves nothing behind on the drive. If that cleanup
itself fails, the drill says so: `.drill-pgdata` holds a copy of the database.
Only one drill runs at a time.

Passing looks like:

```
drill of 2026-12-27: PASS
  3412 file(s) hashed in place on the backup drive
```

Failing names what differed, and exits non-zero:

```
drill of 2026-12-27: FAIL
  purchase: manifest says 137, restored has 136
  migration revision: backup is at 0076, this build's head is 0077
    (a restore would need a migration first)
```

A revision gap is a failure on purpose: a backup you must migrate before you can
use it is not a backup you can lean on in a hurry.

## Restoring for real

```sh
# Into an empty deployment. Refuses a non-empty database unless --force.
# The api service does not mount the backup drive, so mount it here, read-only.
docker compose run --rm -v "/Volumes/YOUR-BACKUP-DRIVE/kitchen-erp:/backups:ro" \
  api kerp restore --from /backups/2026-12-27
```

The restore replaces the schema, loads the dump, re-applies the runtime role's
grants, and copies receipts and photos back into this deployment's own
`RECEIPTS_PATH` and `MEDIA_PATH`, verifying each hash. A receipt that does not
match stops the restore; photo mismatches are reported and the restore
continues. You will also need your `.env` back, and `data/plugins/` if you use
private retailer adapters.

## Updating a deployment to the new database image

From #640 the database runs on an image built here, for Intel and Apple silicon,
in place of `postgis/postgis:16-3.5`, which was for Intel only. PostgreSQL stays at
16 and PostGIS at 3.5, so the existing data is used as it is. The image's text
sorting rules are newer, though, and indexes on text depend on them: `kerp migrate`
notices and rebuilds the indexes, once. Use `make up` for this, not a bare
`docker compose up`: it keeps the app stopped until the indexes are right.

```sh
make backup-now      # a good backup first, and proof that it restores
make backup-drill
git pull
make up              # builds the image, stops the app, migrates, starts the app
```

Expect a line like "Text sorts differently since the database image changed (2.31 to
2.36). Rebuilding the indexes of kerp…". Running `make up` again is safe: if the
rebuild was interrupted it starts over, and otherwise it does nothing. Once all is
well, `docker image rm postgis/postgis:16-3.5` frees the old image's space.

Going back: an index built with one image must not be used with the other. Put back
the earlier version of the repository, start with an empty database volume, and
restore the backup made above. For the same reason, move a household to another
computer with a backup and `kerp restore`, never by copying the database volume.

## When something is wrong

Settings → System carries the state, and the inbox grows a "Backups" row when a
person needs to act, saying what to do for the way the last run failed. The row
clears when a backup succeeds.

| Code | What happened | What to do |
|---|---|---|
| `ok` | The backup was written and verified | Nothing |
| `target_missing` | <a id="target_missing"></a>The marker file was not on the mounted target: the drive is unplugged, or something else is mounted in its place | Plug the drive in, then `make up` (or `docker compose --profile backup up -d --force-recreate backup`) |
| `insufficient_space` | <a id="insufficient_space"></a>Less free space than the next backup needs | Free space on the drive, or lower `BACKUP_KEEP` or `BACKUP_KEEP_MONTHLY` in `.env` and run `make up` so the nightly run uses it too; then `make backup-now` |
| `dump_failed` | <a id="dump_failed"></a>`pg_dump` exited non-zero | Check `docker compose logs backup`; usually the database was unreachable. Wait for the next night or run `make backup-now` |
| `verify_failed` | <a id="verify_failed"></a>The backup did not match its own manifest (the directory was kept as `<date>.bad`), or a receipt or photo the database refers to is missing | Run `make backup-now`. If it says files the database refers to are missing, look for them under `data/`; otherwise, if it fails again, suspect the drive |
| `drill_failed` | <a id="drill_failed"></a>A restore drill found a difference | Read the drill's output: it names each table, file and revision that differed |
| `unexpected` | <a id="unexpected"></a>A pass raised something the loop did not expect | `docker compose logs backup` has the trace, with credentials scrubbed. The loop survives and tries again the next night |

**Status rules**, so amber means the same thing every time:

- backups disabled → ok, "not set up";
- one missed night with a good backup behind it → still ok, "drive not mounted
  last night";
- two missed nights in a row → degraded;
- newest good backup under 36 h → ok; between 36 h and 7 days → degraded;
- no good backup in 7 days, or none ever → degraded.

The thresholds are 36 hours, 7 days and two missed nights. They live in
`BACKUP_LATE` and `BACKUP_OVERDUE` in `backend/app/services/health.py`; this
document quotes them rather than owning them.

**The `disk` check has a blind spot.** It reports free space on the volume
holding `/data` — receipts and photos — which on macOS is the host disk. It does
**not** see Docker's own VM disk, where the database volume lives. Its summary
carries the database's size so you can compare, and you can check the VM disk
with `docker system df`. Keep `DISK_WARN_GB` below the current free space with
the reason written in `.env`, so amber keeps meaning "look now" rather than
"this is always amber".

## Commands

| Command | Does |
|---|---|
| `make backup-now` | One full pass now; exits non-zero if it failed, and says so if the night is already backed up |
| `make backup-drill` | Restore the newest backup into a throwaway database and check it |
| `docker compose logs backup` | What the nightly loop has been doing |
| `kerp backup --out DIR` | A one-off backup; writes no `backup_run` row and is not counted by the health check |
| `kerp restore --from DIR` | Restore into this deployment |
| `kerp backup-drill --from DIR` | Drill a specific backup rather than the newest |
