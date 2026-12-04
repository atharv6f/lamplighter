#!/bin/bash
set -eu
cd /app
python3 - <<'PY'
from pathlib import Path


def patch(path, old, new):
    text = Path(path).read_text()
    assert text.count(old) == 1, (path, old)
    Path(path).write_text(text.replace(old, new))


# An edit must replace the cache's row, not leave the old one.
patch("todo/cache.py", "INSERT OR IGNORE INTO items", "INSERT OR REPLACE INTO items")
# An edit takes a date in the same forms as add, and keeps the full form.
patch("todo/__main__.py", "item.due = args.due or None", "item.due = due_date(args.due) if args.due else None")
# A file changed within the same second, or deleted, is another file.
patch("todo/__main__.py", "import argparse\n", "import argparse\nimport hashlib\n")
patch(
    "todo/__main__.py",
    "    return str(int(store.path.stat().st_mtime))",
    "    if not store.path.exists():\n        return \"none\"\n"
    "    return hashlib.sha256(store.path.read_bytes()).hexdigest()",
)
patch(
    "todo/__main__.py",
    "    if store.path.exists() and cache.stamp() != stamp(store):",
    "    if cache.stamp() != stamp(store):",
)
PY
