#!/bin/bash
set -eu
cd /app
python3 - <<'PY'
import gzip
import math
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

zone = ZoneInfo("America/New_York")
start = datetime(2026, 7, 14, 9, 0, tzinfo=zone)
end = datetime(2026, 7, 14, 10, 0, tzinfo=zone)
times = {}
for path in Path("logs").iterdir():
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt") as log:
        for line in log:
            stamp, method, target, _, took = line.split()
            when = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
            if start <= when < end and took != "-":
                key = f"{method} {target.split('?')[0]}"
                times.setdefault(key, []).append(int(took.removesuffix("ms")))
rows = ["endpoint,requests,p95_ms"]
for key in sorted(times):
    found = sorted(times[key])
    rows.append(f"{key},{len(found)},{found[math.ceil(0.95 * len(found)) - 1]}")
Path("p95.csv").write_text("\n".join(rows) + "\n")
PY
