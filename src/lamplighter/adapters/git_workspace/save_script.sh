# The save: the copy's files as one commit on the base, packed in the scratch.
# Run behind the copy's wall as `bash -c SCRIPT save <base> <date>`. Its git
# folder, index and objects are in the scratch, and the base's objects come
# from that git folder, never the copy's .git, so nothing the agent wrote
# in the copy's .git changes what is saved. No exclude file is read but the
# copy's own .gitignore files: the one in HOME is the agent's to write.
set -euo pipefail
G=("$GIT" -c core.hooksPath=/dev/null -c core.fsmonitor=false
   -c core.attributesFile=/dev/null -c core.excludesFile=/dev/null
   -c attr.tree=4b825dc642cb6eb9a060e54bf8d69288fbee4904)
rm -rf "$SNAP"; mkdir -p "$SNAP/objects"
"${G[@]}" read-tree "$1"
"${G[@]}" add -A -- . ':(exclude,icase).lamplighter'
tree=$("${G[@]}" write-tree)
commit=$(GIT_AUTHOR_DATE="$2" GIT_COMMITTER_DATE="$2" "${G[@]}" commit-tree "$tree" -p "$1" -m snapshot)
printf '%s\n^%s\n' "$commit" "$1" | "${G[@]}" pack-objects -q --revs --thin --stdout > "$SNAP/pack"
printf '%s\n' "$commit" > "$SNAP/commit"
