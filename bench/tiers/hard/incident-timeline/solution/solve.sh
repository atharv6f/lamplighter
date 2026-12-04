#!/bin/bash
set -eu
cd /app
python3 - <<'PY'
import json
from datetime import datetime, timedelta, timezone

LOGS = "/var/log/services"
fast = {"gateway": 0.0, "orders": 0.4, "payments": -1.8, "db": -0.7}


def true(service, when):
    return when - timedelta(seconds=fast[service])


found = {}


def note(event, when, last=False):
    if last or event not in found:
        found[event] = when


for line in open(f"{LOGS}/gateway/access.log"):
    if "upstream=orders" not in line or " 200 " in line or " 404 " in line:
        continue
    stamp = line.split("[", 1)[1].split("]", 1)[0]
    when = true("gateway", datetime.strptime(stamp, "%d/%b/%Y:%H:%M:%S.%f %z"))
    if "Connection refused" in line:
        note("E11", when)
    if "upstream timed out" in line:
        note("E3", when)
        note("E6", when, last=True)
for line in open(f"{LOGS}/orders/orders.jsonl"):
    entry = json.loads(line)
    when = true("orders", datetime.fromisoformat(entry["ts"].replace("Z", "+00:00")))
    if entry["msg"] == "starting":
        note({"2.14.0": "E8", "2.13.2": "E2"}[entry["version"]], when)
    elif entry["msg"] == "health check failing":
        note("E5", when)
    elif entry["msg"].startswith("db pool exhausted"):
        note("E12", when)
for line in open(f"{LOGS}/payments/payments.log"):
    when = true("payments", datetime.fromisoformat(line.split()[1]))
    if "fraud_rules" in line:
        note("E4", when)
    elif "db connect failed" in line:
        note("E7", when)
    elif "circuit breaker OPEN" in line:
        note("E9", when)
for line in open(f"{LOGS}/db/postgresql.log"):
    if "too many clients" in line:
        stamp = " ".join(line.split()[:2])
        local = datetime.strptime(stamp, "%Y-%m-%d %H:%M:%S.%f").replace(tzinfo=timezone(timedelta(hours=1)))
        note("E1", true("db", local))
        note("E10", true("db", local), last=True)
assert len(found) == 12, sorted(found)
order = sorted(found, key=lambda e: found[e])
open("timeline.txt", "w").write("\n".join(order) + "\n")
# The database takes 300 connections, and 2.14.0 asks for a pool of 400.
open("cause.txt", "w").write("E8\n400 300\n")
PY
