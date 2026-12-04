#!/bin/bash
# Adds ListHeader and ListPostHeader to mailkit's header registry, and maps
# the six List-* headers to them.
set -eu
python3 - "$(dirname "$0")/list_headers.py" <<'PY'
import sys
from pathlib import Path

path = Path("/app/mailkit/headerregistry.py")
text = path.read_text()
classes = Path(sys.argv[1]).read_text()
marker = "\n# The header factory #\n"
assert text.count(marker) == 1
text = text.replace(marker, classes + "\n" + marker)
entry = "    'references':                   ReferencesHeader,\n"
assert text.count(entry) == 1
names = ["list-help", "list-unsubscribe", "list-subscribe", "list-owner", "list-archive"]
added = "".join(f"    {name!r}: ListHeader,\n" for name in names) + "    'list-post': ListPostHeader,\n"
text = text.replace(entry, entry + added)
path.write_text(text)
PY
