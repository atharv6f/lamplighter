# Takes a snapshot: copies what changed since the latest one, and
# hard-links what did not.

# True when two files have the same permission bits and the same bytes.
same_file() {
  [[ $(stat -c %a -- "$1") == "$(stat -c %a -- "$2")" ]] && cmp -s -- "$1" "$2"
}

take_snapshot() {
  local stamp latest partial source name relative from to previous
  local files=0 copied=0 linked=0 bytes=0
  stamp=$(snapshot_stamp) || exit $?
  mkdir -p -- "$dest" || die "cannot make $dest" 1
  latest=$(latest_snapshot)
  [[ $stamp != "$latest" ]] || die "snapshot $stamp already exists" 3
  [[ -z $latest || $stamp > $latest ]] || die "snapshot $stamp is older than $latest" 3
  # Built under another name and renamed when whole, so a snapshot cut
  # short is never taken for a finished one.
  partial=$dest/.partial-$stamp
  rm -rf -- "$partial"
  mkdir -- "$partial"
  for source in "${sources[@]}"; do
    name=${source##*/}
    while IFS= read -r -d '' relative; do
      from=$source/$relative
      to=$partial/$name/$relative
      previous=$dest/$latest/$name/$relative
      mkdir -p -- "${to%/*}"
      files=$((files + 1))
      if [[ -L $from ]]; then
        ln -s -- "$(readlink -- "$from")" "$to"
        copied=$((copied + 1))
      elif [[ -n $latest && -f $previous && ! -L $previous ]] && same_file "$from" "$previous"; then
        ln -- "$previous" "$to"
        linked=$((linked + 1))
      else
        cp -p -- "$from" "$to"
        copied=$((copied + 1))
        bytes=$((bytes + $(stat -c %s -- "$from")))
      fi
    done < <(files_of "$source")
  done
  write_manifest "$partial"
  mv -- "$partial" "$dest/$stamp"
  printf 'snapshot %s: %d files, %d copied, %d linked, %d bytes copied\n' \
    "$stamp" "$files" "$copied" "$linked" "$bytes"
}
