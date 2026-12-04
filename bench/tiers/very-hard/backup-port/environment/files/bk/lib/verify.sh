# Checks a snapshot's files against its manifest.

verify_snapshot() {
  local name=$1 root path problems=0
  local -A listed=()
  if [[ -z $name ]]; then
    name=$(latest_snapshot)
    [[ -n $name ]] || die "no snapshots" 1
  fi
  is_snapshot "$name" || die "no snapshot $name" 2
  root=$dest/$name
  read_manifest "$name" listed
  while IFS= read -r -d '' path; do
    if [[ -z ${listed[$path]+set} ]]; then
      printf 'extra %s\n' "$path"
    elif [[ ! -e $root/$path && ! -L $root/$path ]]; then
      printf 'missing %s\n' "$path"
    elif [[ $(fingerprint "$root/$path") != "${listed[$path]}" ]]; then
      printf 'changed %s\n' "$path"
    else
      continue
    fi
    problems=$((problems + 1))
  done < <(
    {
      for path in "${!listed[@]}"; do
        printf '%s\0' "$path"
      done
      paths_in "$root"
    } | sort -zu
  )
  if ((problems == 0)); then
    printf 'ok %s\n' "$name"
  else
    printf '%s: %d problems\n' "$name" "$problems"
    exit 1
  fi
}
