# The manifest: one line per file and link of a snapshot, its fingerprint,
# two spaces, and its path, sorted by path.

# A file's fingerprint is the SHA-256 of its bytes; a link's is L and the
# SHA-256 of where it points.
fingerprint() {
  if [[ -L $1 ]]; then
    printf 'L%s' "$(printf '%s' "$(readlink -- "$1")" | sha256sum | cut -c1-64)"
  else
    sha256sum <"$1" | cut -c1-64
  fi
}

# Prints each file and link in a snapshot's folder, as a path relative to
# it, sorted, each ending in a NUL byte. The manifest itself sits at the top
# and every file below a source's folder, so it is never among them.
paths_in() {
  (cd -- "$1" && find . -mindepth 2 \( -type f -o -type l \) -printf '%P\0') | sort -z
}

write_manifest() {
  local root=$1 path
  while IFS= read -r -d '' path; do
    printf '%s  %s\n' "$(fingerprint "$root/$path")" "$path"
  done < <(paths_in "$root") >"$root/MANIFEST"
}

# Fills the associative array named by the second argument with each path
# of a snapshot's manifest and its fingerprint.
read_manifest() {
  local name=$1 line
  local -n into=$2
  [[ -f $dest/$name/MANIFEST ]] || die "$name has no MANIFEST" 1
  while IFS= read -r line; do
    into[${line#*  }]=${line%%  *}
  done <"$dest/$name/MANIFEST"
}
