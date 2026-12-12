# Makes the fresh export a git repository of one commit, so tests that read
# their own repository (its file list, a version from git) can run there.
# Run behind a wall as `bash -c SCRIPT repository <date>`, in the export.
# No attribute, exclude file, hook or fsmonitor is read, so the commit holds
# every file of the export as it is, though a .gitignore names it. No
# maintenance starts, as one would run on, detached, into the tests.
set -euo pipefail
G=("$GIT" -c core.hooksPath=/dev/null -c core.fsmonitor=false
   -c core.attributesFile=/dev/null -c core.excludesFile=/dev/null
   -c attr.tree=4b825dc642cb6eb9a060e54bf8d69288fbee4904
   -c gc.auto=0 -c maintenance.auto=false)
"${G[@]}" init -q --template= --initial-branch=snapshot .
"${G[@]}" add --all --force -- .
GIT_AUTHOR_DATE="$1" GIT_COMMITTER_DATE="$1" "${G[@]}" commit -q --no-verify -m snapshot
