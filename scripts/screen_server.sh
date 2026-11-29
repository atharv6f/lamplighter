#!/bin/sh
# Starts one screen server on 127.0.0.1, in the foreground, after checking
# the base and the adapter against the hashes that name them.
#
#   scripts/screen_server.sh PORT WEIGHTS_SHA256 ADAPTER_SHA256 CONCURRENCY
#
# ADAPTER_SHA256 is `none` for the base alone. The server gets no variable
# of your shell but the ones named here, downloads are off, and Python is
# isolated, so no module in the folder the script was started from is
# imported. It reads only the base and the adapter given.
set -eu

[ $# -eq 4 ] || {
  echo "usage: $0 PORT WEIGHTS_SHA256 ADAPTER_SHA256 CONCURRENCY" >&2
  exit 2
}
port=$1 weights=$2 adapter=$3 slots=$4
repo="$(cd "$(dirname "$0")/.." && pwd)"
home="$HOME/lamplighter-models/screen"

# The checks are the harness's own, so the script and the harness agree on
# what a base, an adapter and a port are. A failed check stops the script.
uv run --project "$repo" lamplighter screen check-server \
  "$port" "$weights" "$adapter" "$slots"

# A run sends only to a server whose command line names its own base and
# adapter, so these paths are written exactly as the harness writes them.
if [ "$adapter" = none ]; then
  set --
else
  set -- --adapter-path "$home/adapters/$adapter/adapter"
fi
bin="$home/env/bin"
# A request that would fill the prompt cache past 256 MiB drops old
# entries, so a run of large windows never holds the memory.
exec env -i HOME="$HOME" PATH="$bin:/usr/bin:/bin" \
  HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 \
  "$bin/python" -I -m mlx_lm.server --host 127.0.0.1 --port "$port" \
  --model "$home/bases/$weights" "$@" \
  --decode-concurrency "$slots" --prompt-concurrency "$slots" \
  --prompt-cache-bytes 268435456 \
  --allowed-origins "http://127.0.0.1:$port"
