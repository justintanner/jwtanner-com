#!/bin/sh
# Writes the newest commits to assets/recent-commits.tsv for the homepage
# "Proof" panel, one commit per line: short hash, commit date (YYYY-MM-DD)
# and subject, separated by tabs.
#
# Netlify runs this before `hugo` (see netlify.toml). Run it locally before
# `hugo server` to see the panel. It never fails the build: without git
# history the file is removed and the homepage hides the panel.
#
# Usage: sh scripts/recent-commits.sh [count]   (default 3)

out="assets/recent-commits.tsv"
count="${1:-3}"

# A shallow clone may hold fewer commits than the panel shows.
if [ "$(git rev-parse --is-shallow-repository 2>/dev/null)" = "true" ]; then
  GIT_TERMINAL_PROMPT=0 git fetch --quiet --deepen="$count" 2>/dev/null || true
fi

if ! git log -n "$count" --no-merges --pretty=format:'%h%x09%cs%x09%s' > "$out" 2>/dev/null; then
  rm -f "$out"
fi

exit 0
