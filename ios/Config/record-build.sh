#!/bin/sh
# Writes which build this is into the app, where its Settings show it. Runs on every build.
# Like the server's version: the short commit, and whether anything had changed since.
# The time of the build tells two builds with changes apart, which the commit can't.
set -eu
out="$TARGET_BUILD_DIR/$UNLOCALIZED_RESOURCES_FOLDER_PATH/build.json"
cd "$SRCROOT"
commit=$(git rev-parse --short HEAD 2>/dev/null || true)
committed=$(TZ=UTC git show -s --format=%cd --date=format-local:%Y-%m-%dT%H:%M:%SZ HEAD 2>/dev/null || true)
changed=false
# Only this folder goes into the app. Ignored files, such as Local.xcconfig, don't count.
if [ -n "$(git status --porcelain -- . 2>/dev/null || true)" ]; then changed=true; fi
mkdir -p "$(dirname "$out")"
printf '{"commit":"%s","committed":"%s","hasChanges":%s,"built":"%s"}\n' \
  "$commit" "$committed" "$changed" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" > "$out"
