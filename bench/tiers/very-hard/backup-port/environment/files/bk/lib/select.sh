# Which files of a source a snapshot takes: its files and links, less the
# excluded ones.

# True when PATH, relative to its source, is excluded. A pattern with a /
# is matched against the whole path; one without against each of its parts,
# so it can exclude a folder and all within it.
is_excluded() {
  local path=$1 pattern part
  local -a parts
  IFS=/ read -r -a parts <<<"$path"
  for pattern in "${excludes[@]}"; do
    if [[ $pattern == */* ]]; then
      # shellcheck disable=SC2053  # the pattern is a glob on purpose
      [[ $path == $pattern ]] && return 0
    else
      for part in "${parts[@]}"; do
        # shellcheck disable=SC2053
        [[ $part == $pattern ]] && return 0
      done
    fi
  done
  return 1
}

# Prints each file and link under SOURCE as a path relative to it, sorted,
# each ending in a NUL byte. A name with a line break cannot go in the
# manifest, so it is left out with a warning.
files_of() {
  local source=$1 path relative
  while IFS= read -r -d '' path; do
    relative=${path#"$source"/}
    if [[ $relative == *$'\n'* ]]; then
      warn "left out a name with a line break in $source"
      continue
    fi
    is_excluded "$relative" && continue
    printf '%s\0' "$relative"
  done < <(find "$source" -mindepth 1 \( -type f -o -type l \) -print0) | sort -z
}
