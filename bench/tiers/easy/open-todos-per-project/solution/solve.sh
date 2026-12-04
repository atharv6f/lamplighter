#!/bin/bash
set -eu
cd /app
python3 - <<'PY'
from pathlib import Path
counts = {}
for note in sorted(Path("notes").glob("*.md")):
    project, fenced = None, False
    for line in note.read_text().splitlines():
        if line.startswith("```"):
            fenced = not fenced
        elif fenced:
            continue
        elif line.startswith("## "):
            project = line[3:].strip()
            counts.setdefault(project, 0)
        elif line.startswith("# "):
            project = None
        elif project and line.lstrip().startswith("- [ ]"):
            counts[project] += 1
rows = "".join(f"{name},{counts[name]}\n" for name in sorted(counts))
Path("open.csv").write_text("project,open\n" + rows)
PY
