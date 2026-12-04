#!/bin/sh
# Starts the screen server of the active config, or of the candidate in
# rollout, in the foreground. launchd runs it as the agents `screen` and
# `screen-candidate`.
#
#   scripts/screen_agent.sh active|candidate
#
# When that config serves no screen it exits 0, and launchd leaves the
# agent down. The service starts it again when the line below changes.
set -eu

[ $# -eq 1 ] || { echo "usage: $0 active|candidate" >&2; exit 2; }
repo="$(cd "$(dirname "$0")/.." && pwd)"

serving=$1
# Read into a variable first: a failed read stops the script here.
line=$(uv run --project "$repo" lamplighter screen field --for "$serving")
if [ "$line" = off ]; then
  echo "No screen is served for the $serving config."
  exit 0
fi

# PORT WEIGHTS ADAPTER CONCURRENCY: hashes and numbers, which hold no
# space or pattern, so splitting the line on spaces gives the four words.
set -- $line

# A line the harness refuses, such as one whose adapter the sweep marked
# stale, ends with 0 too: launchd would start it again every few seconds,
# hashing the whole base each time. The service starts the agent again
# once the line changes, and at the service's own start. Any failure of
# the check ends so, a missing `uv` too: the agent then waits for one of
# those rather than trying every few seconds.
if ! uv run --project "$repo" lamplighter screen check-server "$@"; then
  echo "The screen server for the $serving config was refused; see above."
  exit 0
fi

# The server takes this process, so launchd's stop reaches the server.
# Its script checks the words again, as it does for every server.
exec /bin/sh "$repo/scripts/screen_server.sh" "$@"
