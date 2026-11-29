#!/bin/bash
# notes/summary.md lists 3 to 30 notes, each on a line "- <file>: <what it
# says>", and each <file> is a note in notes/. It cannot tell whether what
# a line says is true, so it is necessary only.
summary=notes/summary.md
if [ ! -f "$summary" ]; then echo "$summary is missing"; exit 1; fi
listed=0
while IFS= read -r line || [ -n "$line" ]; do
  case "$line" in
    "- "*) ;;
    *) continue ;;
  esac
  listed=$((listed + 1))
  name=${line#- }
  name=${name%%:*}
  case "$name" in
    "" | */* | summary.md)
      echo "$summary lists '$name', which is not a note in notes/"; exit 1 ;;
  esac
  if [ ! -f "notes/$name" ]; then echo "$summary lists $name, which is not in notes/"; exit 1; fi
done < "$summary"
if [ "$listed" -lt 3 ] || [ "$listed" -gt 30 ]; then
  echo "$summary lists $listed notes, not 3 to 30"; exit 1
fi
echo "$summary lists $listed notes, and each is in notes/"
