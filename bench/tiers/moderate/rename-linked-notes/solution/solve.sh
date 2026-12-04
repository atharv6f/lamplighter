#!/bin/bash
set -eu
cd /app
python3 - <<'PY'
import csv
import re
from pathlib import Path

renames = {row["old"]: row["new"] for row in csv.DictReader(open("renames.csv"))}
link = re.compile(r"(!?\[\[)([^\]|#]+)([^\]]*\]\])")
notes = Path("notes")
for path in sorted(notes.glob("*.md")):
    text = link.sub(lambda m: m[1] + renames.get(m[2], m[2]) + m[3], path.read_text())
    path.write_text(text)
for old, new in renames.items():
    (notes / f"{old}.md").rename(notes / f"{new}.md")
linked = set()
for path in notes.glob("*.md"):
    linked |= {m[2] for m in link.finditer(path.read_text()) if m[2] != path.stem}
orphans = sorted(p.stem for p in notes.glob("*.md") if p.stem not in linked)
Path("orphans.txt").write_text("".join(f"{o}\n" for o in orphans))
PY
