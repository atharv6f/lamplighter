# Which snapshots to keep: the latest, the newest of each of the last
# keep_daily days that have one, and likewise for ISO weeks and months.

# Fills the associative array named by the second argument with why each
# snapshot is kept, such as "latest,daily", or "" when it is not. The
# first argument names an array of the snapshots, oldest first.
keep_reasons() {
  local -n all=$1 reasons=$2
  local i name day week month
  local -A days=() weeks=() months=()
  local daily=0 weekly=0 monthly=0
  local -a kept_for
  for ((i = ${#all[@]} - 1; i >= 0; i--)); do
    name=${all[i]}
    day=${name:0:10}
    week=$(date -u -d "$day" +%G-W%V)
    month=${name:0:7}
    kept_for=()
    if ((i == ${#all[@]} - 1)); then
      kept_for+=(latest)
    fi
    # Walking newest first, the first snapshot seen of a day is its newest.
    if [[ -z ${days[$day]:-} ]]; then
      days[$day]=1
      if ((daily < keep_daily)); then
        kept_for+=(daily)
        daily=$((daily + 1))
      fi
    fi
    if [[ -z ${weeks[$week]:-} ]]; then
      weeks[$week]=1
      if ((weekly < keep_weekly)); then
        kept_for+=(weekly)
        weekly=$((weekly + 1))
      fi
    fi
    if [[ -z ${months[$month]:-} ]]; then
      months[$month]=1
      if ((monthly < keep_monthly)); then
        kept_for+=(monthly)
        monthly=$((monthly + 1))
      fi
    fi
    reasons[$name]=$(
      IFS=,
      printf '%s' "${kept_for[*]}"
    )
  done
}

list_snapshots() {
  local name count
  local -a names
  local -A reasons_by_name=()
  mapfile -t names < <(snapshot_names)
  if [[ ${#names[@]} -eq 0 ]]; then
    printf 'no snapshots\n'
    return 0
  fi
  keep_reasons names reasons_by_name
  for name in "${names[@]}"; do
    if [[ -f $dest/$name/MANIFEST ]]; then
      count=$(wc -l <"$dest/$name/MANIFEST")
    else
      count=?
    fi
    printf '%s  %s files  %s\n' "$name" "$count" "${reasons_by_name[$name]:--}"
  done
}

# SHOW_OR_REMOVE is "show" for a dry run, which only says what it would do.
prune_snapshots() {
  local show_or_remove=$1 name
  local -a names
  local -A reasons_by_name=()
  mapfile -t names < <(snapshot_names)
  if [[ ${#names[@]} -eq 0 ]]; then
    printf 'no snapshots\n'
    return 0
  fi
  keep_reasons names reasons_by_name
  for name in "${names[@]}"; do
    if [[ -n ${reasons_by_name[$name]} ]]; then
      printf 'keep %s (%s)\n' "$name" "${reasons_by_name[$name]}"
    elif [[ $show_or_remove == show ]]; then
      printf 'would remove %s\n' "$name"
    else
      rm -rf -- "${dest:?}/$name"
      printf 'removed %s\n' "$name"
    fi
  done
}
