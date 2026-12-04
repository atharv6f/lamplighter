# Messages, the clock snapshots are named by, and which names are snapshots.

die() {
  printf 'bk: %s\n' "$1" >&2
  exit "${2:-1}"
}

warn() {
  printf 'bk: %s\n' "$1" >&2
}

# BK_NOW stands in for the clock: a UTC time written YYYY-MM-DD HH:MM:SS.
# Prints the snapshot name for it, such as 2026-03-01T094500.
snapshot_stamp() {
  local now=${BK_NOW:-}
  [[ -n $now ]] || die "BK_NOW is not set" 2
  [[ $now =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}\ [0-9]{2}:[0-9]{2}:[0-9]{2}$ ]] ||
    die "BK_NOW is not YYYY-MM-DD HH:MM:SS: $now" 2
  date -u -d "$now" +%Y-%m-%dT%H%M%S 2>/dev/null || die "BK_NOW is not a real time: $now" 2
}

# True when NAME is a snapshot in the destination: a real folder named
# like a stamp. A half-made snapshot's folder starts with .partial- instead.
is_snapshot() {
  [[ $1 =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{6}$ && -d $dest/$1 && ! -L $dest/$1 ]]
}

# The snapshots in the destination, oldest first, one per line.
snapshot_names() {
  local entry
  [[ -d $dest ]] || return 0
  for entry in "$dest"/*; do
    if is_snapshot "${entry##*/}"; then
      printf '%s\n' "${entry##*/}"
    fi
  done
}

latest_snapshot() {
  snapshot_names | tail -n 1
}
