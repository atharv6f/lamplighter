#!/bin/bash
set -eu
cd /app
python3 - <<'PY'
import re
from pathlib import Path
# A domain is at least two labels, so a full stop after it is left out.
address = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
found = set()
for path in Path("notes").rglob("*"):
    if path.is_file():
        found |= {m.group().lower() for m in address.finditer(path.read_text())}
Path("emails.txt").write_text("".join(f"{a}\n" for a in sorted(found)))
PY
