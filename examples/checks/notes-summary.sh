#!/bin/bash
# notes/summary.md lists 3 to 30 notes, each once, each on a line
# "- <file>: <what it says>", and each <file> is a note in notes/. Other
# lines, such as a heading, are let be. It cannot tell whether what a
# line says is true, so it is necessary only.
summary=notes/summary.md
if [ ! -f "$summary" ]; then echo "$summary is missing"; exit 1; fi
listed=0
# Each name seen, between slashes. A note's name has no slash.
seen=/
while IFS= read -r line || [ -n "$line" ]; do
  case "$line" in
    "- "*) ;;
    *) continue ;;
  esac
  entry=${line#- }
  case "$entry" in
    *": "?*) ;;
    *) echo "$summary has the line '$line', not '- <file>: <what it says>'"; exit 1 ;;
  esac
  name=${entry%%: *}
  case "$name" in
    */*) echo "$summary lists '$name', which is not a note in notes/"; exit 1 ;;
  esac
  # A Mac's drive does not tell Summary.md from summary.md.
  shopt -s nocasematch
  case "$name" in
    summary.md) shopt -u nocasematch; echo "$summary lists itself as $name"; exit 1 ;;
  esac
  shopt -u nocasematch
  if [ ! -f "notes/$name" ]; then echo "$summary lists $name, which is not in notes/"; exit 1; fi
  case "$seen" in
    *"/$name/"*) echo "$summary lists $name twice"; exit 1 ;;
  esac
  seen="$seen$name/"
  listed=$((listed + 1))
done < "$summary"
if [ "$listed" -lt 3 ] || [ "$listed" -gt 30 ]; then
  echo "$summary lists $listed notes, not 3 to 30"; exit 1
fi
echo "$summary lists $listed notes, each once, and each is in notes/"
