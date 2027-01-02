# Receipts, the iPhone app

Scans paper receipts, names them by date and store, and keeps them until they reach
the household's server. The specification is `docs/spec/19-phase-6-ios-capture.md`.

It is being built in steps: so far it scans, names and keeps receipts (#637), and sends
them to the household's server (#641). iOS gives it about 30 seconds to finish after you
leave it, and may let it send more later; receipts go from the phone 30 days after the
server took them. It also carries the household's recipes, to read and search with no
signal (#706, `docs/spec/21-phase-6-kitchen-companion.md`), once the server allows it.

| Folder | What it holds |
|---|---|
| `CaptureKit/` | Everything the app decides, as plain Swift with tests and no screens |
| `App/` | The screens |
| `Config/` | Build settings; yours go in an untracked `Local.xcconfig` |

It needs Xcode 27 and runs on iOS 26 and later.

## Working on it

`make ios-test` lints, runs the tests on the Mac and builds the app. `make ios-fmt`
formats it. CI runs the first on a Mac when `ios/` changes.

To look at the screens with invented receipts, run the app in a simulator with the
argument `--sample-receipts` (debug builds only; they go in a temporary folder). Add
`--first-run` for an empty phone and the introduction, or `--overdue` with a code in
`CONNECTION_CODE` for receipts that have waited for days.
"Scan a receipt" then adds an invented one, since a simulator has no camera.

Files added under `App/` join the app by themselves. When Xcode does rewrite the project
file it drops the `pii-scan` comments on `buildActionMask`; put them back before committing.

## Which build is on the phone

**Settings > This build** in the app shows the version, the commit, whether the files had
changed since it, and when it was built; "Copy build details" puts that in one line for an
issue. Every build writes it (`Config/record-build.sh`). Two builds with uncommitted
changes show the same commit, so compare their times.

## On your iPhone

1. Copy `Config/Local.xcconfig.example` to `Config/Local.xcconfig` and fill it in.
2. Connect the phone with a cable and tap **Trust**.
3. On the phone, turn on **Settings > Privacy & Security > Developer Mode**. It restarts.
4. Open `KitchenCapture.xcodeproj`, choose the phone at the top, and press Run.

Then connect it: in the web app open **Settings > API tokens > Connect a phone**, and in
Receipts open its settings and scan the code. Plain `http://` works only for addresses on
the home network.

If the server's address changes, the app looks for it at the others it knows, and learns
new ones each time it syncs. Two things make that dependable: give the server's computer
a `.local` name (on a Mac, **System Settings > General > Sharing**, at the bottom), and
reserve its address in your router. In the app, **Settings > Address** corrects it by hand.

Never commit a scanned receipt or a screenshot of one: see `SECURITY.md`.
