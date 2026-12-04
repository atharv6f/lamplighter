# The save: the copy's files as one commit on the base, packed in the scratch.
# Run behind the copy's wall as `bash -c SCRIPT save <head> <base> <date>`.
# Its git folder, index and objects are in the scratch, and the head's and
# base's objects come from that git folder, never the copy's .git, so
# nothing the agent wrote in the copy's .git changes what is saved. The
# index starts from the head, so every file the head has is saved though a
# .gitignore names it; the commit's parent is the base. No exclude file is
# read but the copy's own .gitignore files: the one in HOME is the agent's
# to write.
set -euo pipefail
G=("$GIT" -c core.hooksPath=/dev/null -c core.fsmonitor=false
   -c core.attributesFile=/dev/null -c core.excludesFile=/dev/null
   -c attr.tree=4b825dc642cb6eb9a060e54bf8d69288fbee4904)
rm -rf "$SNAP"; mkdir -p "$SNAP/objects"
"${G[@]}" read-tree "$1"
"${G[@]}" add -A -- . ':(exclude,icase).lamplighter'
tree=$("${G[@]}" write-tree)
commit=$(GIT_AUTHOR_DATE="$3" GIT_COMMITTER_DATE="$3" "${G[@]}" commit-tree "$tree" -p "$2" -m snapshot)
printf '%s\n^%s\n' "$commit" "$2" | "${G[@]}" pack-objects -q --revs --thin --stdout > "$SNAP/pack"
printf '%s\n' "$commit" > "$SNAP/commit"
