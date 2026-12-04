# Says what changed between two snapshots, by their manifests.

compare_snapshots() {
  local old=$1 new=$2 path changes=0
  local -A before=() after=()
  is_snapshot "$old" || die "no snapshot $old" 2
  is_snapshot "$new" || die "no snapshot $new" 2
  read_manifest "$old" before
  read_manifest "$new" after
  while IFS= read -r -d '' path; do
    if [[ -z ${before[$path]+set} ]]; then
      printf '+ %s\n' "$path"
    elif [[ -z ${after[$path]+set} ]]; then
      printf -- '- %s\n' "$path"
    elif [[ ${before[$path]} != "${after[$path]}" ]]; then
      printf '~ %s\n' "$path"
    else
      continue
    fi
    changes=$((changes + 1))
  done < <(
    for path in "${!before[@]}" "${!after[@]}"; do
      printf '%s\0' "$path"
    done | sort -zu
  )
  printf '%d changes\n' "$changes"
}
