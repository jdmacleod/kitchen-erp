#!/bin/sh
# Print the short commit a git directory has checked out, or "unknown".
#
# For the image build, which has no git: it reads HEAD and the refs as files. It
# never guesses. A linked worktree (whose .git is a file pointing elsewhere), a
# download without .git and a layout it does not know all print "unknown".
#
# It cannot see uncommitted changes, so the application marks this commit
# "-unverified" (app/core/build_identity.py).
set -eu

dir=$1
commit=
if [ -f "$dir/HEAD" ]; then
  head=$(cat "$dir/HEAD")
  case $head in
    "ref: "*)
      ref=${head#ref: }
      if [ -f "$dir/$ref" ]; then
        commit=$(cat "$dir/$ref")
      elif [ -f "$dir/packed-refs" ]; then
        # The whole name must match: refs/heads/main is not refs/heads/main-2.
        commit=$(awk -v ref="$ref" '$2 == ref { print $1; exit }' "$dir/packed-refs")
      fi
      ;;
    *) commit=$head ;; # detached: HEAD is the commit itself
  esac
fi

case $commit in
  "" | *[!0-9a-f]*) echo unknown ;;
  *) printf '%.8s\n' "$commit" ;;
esac
