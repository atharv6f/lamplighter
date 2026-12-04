# Copies a file or folder out of a snapshot.

# PATH is relative to the snapshot, such as docs/notes.txt, with no part
# that is . or .., and TARGET must not exist yet.
restore_path() {
  local name=$1 path=$2 target=$3 root count
  is_snapshot "$name" || die "no snapshot $name" 2
  if [[ -z $path || $path == /* || /$path/ == */../* || /$path/ == */./* ]]; then
    die "bad path: $path" 2
  fi
  root=$dest/$name
  # The manifest is the snapshot's own record, not something backed up.
  if [[ $path == MANIFEST || ! (-e $root/$path || -L $root/$path) ]]; then
    die "nothing at $path in $name" 2
  fi
  [[ ! -e $target && ! -L $target ]] || die "$target already exists" 2
  mkdir -p -- "$(dirname -- "$target")"
  cp -a -- "$root/$path" "$target" || die "cannot restore to $target" 1
  count=$(find "$target" \( -type f -o -type l \) -printf . | wc -c)
  printf 'restored %d files to %s\n' "$count" "$target"
}
