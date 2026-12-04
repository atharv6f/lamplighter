#!/usr/bin/env python3
"""Write four services' made-up logs of one morning, with an outage planted in them."""

import json
import os
import random
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path("/var/log/services")
UTC = timezone.utc
CET = timezone(timedelta(hours=1))
START = datetime(2027, 3, 14, 8, 0, tzinfo=UTC)
END = datetime(2027, 3, 14, 11, 0, tzinfo=UTC)
# How far each host's clock was ahead of true time, in seconds.
AHEAD = {"gateway": 0.0, "orders": 0.4, "payments": -1.8, "db": -0.7}
rng = random.Random(31415)


def at(hour: int, minute: int, second: float) -> datetime:
    whole = int(second)
    return datetime(
        2027, 3, 14, hour, minute, whole, round((second - whole) * 1e6), tzinfo=UTC
    )


def shown(service: str, when: datetime) -> datetime:
    return when + timedelta(seconds=AHEAD[service])


def ms(when: datetime) -> str:
    return f"{when.microsecond // 1000:03d}"


def gateway_line(when: datetime, status: int, path: str, upstream: str, note: str) -> str:
    local = shown("gateway", when).astimezone(CET)
    stamp = local.strftime("%d/%b/%Y:%H:%M:%S.") + ms(local) + " +0100"
    ip = f"10.0.{rng.randint(1, 9)}.{rng.randint(2, 250)}"
    took = rng.randint(3, 400) / 1000
    extra = f' err="{note}"' if note else ""
    return (
        f'{ip} - - [{stamp}] "GET {path} HTTP/1.1" {status} {rng.randint(90, 4000)}'
        f' "-" "photos-app/5.1" rt={took:.3f} upstream={upstream}{extra}'
    )


def orders_line(when: datetime, level: str, msg: str, **fields: object) -> str:
    stamp = shown("orders", when)
    body = {"ts": stamp.strftime("%Y-%m-%dT%H:%M:%S.") + ms(stamp) + "Z", "level": level}
    body["msg"] = msg
    body.update(fields)
    return json.dumps(body)


def payments_line(when: datetime, text: str) -> str:
    stamp = shown("payments", when)
    head = stamp.strftime("%Y-%m-%dT%H:%M:%S.") + ms(stamp) + "+00:00"
    return f"<14>1 {head} pay-1 payments 2211 - - {text}"


def db_line(when: datetime, level: str, text: str) -> str:
    local = shown("db", when).astimezone(CET)
    stamp = local.strftime("%Y-%m-%d %H:%M:%S.") + ms(local) + " CET"
    return f"{stamp} [{rng.randint(4000, 9000)}] {level}:  {text}"


def background(service: str, when: datetime) -> str:
    if service == "gateway":
        kind = rng.random()
        if kind < 0.6:
            return gateway_line(when, 200, f"/api/orders/{rng.randint(1, 99999)}", "orders", "")
        if kind < 0.9:
            return gateway_line(when, 200, "/api/pay/status", "payments", "")
        return gateway_line(when, 404, f"/api/orders/{rng.randint(1, 99999)}x", "orders", "")
    if service == "orders":
        kind = rng.random()
        if kind < 0.85:
            return orders_line(when, "info", "order created", order=rng.randint(1, 99999))
        if kind < 0.97:
            return orders_line(when, "info", "order shipped", order=rng.randint(1, 99999))
        return orders_line(when, "warn", "validation failed", field="postcode")
    if service == "payments":
        kind = rng.random()
        if kind < 0.9:
            return payments_line(when, f"charge ok id=ch_{rng.randint(10**6, 10**7)}")
        return payments_line(when, f"charge declined id=ch_{rng.randint(10**6, 10**7)} reason=card")
    kind = rng.random()
    if kind < 0.7:
        user = rng.choice(["orders", "orders", "payments", "reports"])
        return db_line(when, "LOG", f"connection authorized: user={user} database=shop")
    if kind < 0.95:
        return db_line(when, "LOG", "disconnection: session time: 0:00:0" + str(rng.randint(1, 9)))
    return db_line(when, "LOG", "checkpoint complete: wrote 412 buffers")


# The planted morning, in true time. Each entry is a log line of the event,
# or of the errors around it; the events asked about are named in events.md.
planted: dict[str, list[tuple[datetime, str]]] = {s: [] for s in AHEAD}
planted["db"].append((at(7, 59, 0.5), db_line(at(7, 59, 0.5), "LOG", "database system is ready to accept connections; max_connections=300")))
# A: a change on payments that has nothing to do with the outage.
planted["payments"].append((at(9, 40, 0.0), payments_line(at(9, 40, 0.0), "config reloaded: fraud_rules=v31")))
planted["orders"].append((at(9, 41, 9.5), orders_line(at(9, 41, 9.5), "info", "shutting down for deploy")))
# C: the gateway finds orders down while it restarts.
planted["gateway"].append((at(9, 41, 9.9), gateway_line(at(9, 41, 9.9), 502, "/api/orders/77", "orders", "connect() failed (111: Connection refused)")))
# B: the cause. A pool of 400 against a database that takes 300.
planted["orders"].append((at(9, 41, 10.2), orders_line(at(9, 41, 10.2), "info", "starting", version="2.14.0", db_pool_size=400)))
# D, E, F: the database fills up, and orders and payments both fail to connect.
outage_end = at(9, 47, 5.3)
moment = at(9, 41, 31.5)
while moment < outage_end:
    user = "orders" if rng.random() < 0.8 else "payments"
    planted["db"].append((moment, db_line(moment, "FATAL", f"sorry, too many clients already (user={user})")))
    moment += timedelta(milliseconds=rng.randint(300, 2500))
planted["db"].append((outage_end, db_line(outage_end, "FATAL", "sorry, too many clients already (user=orders)")))
moment = at(9, 41, 31.9)
while moment < at(9, 47, 0.0):
    planted["orders"].append((moment, orders_line(moment, "error", "db pool exhausted, request failed", pool_size=400, in_use=400)))
    moment += timedelta(milliseconds=rng.randint(200, 1500))
moment = at(9, 41, 32.6)
while moment < at(9, 47, 1.0):
    planted["payments"].append((moment, payments_line(moment, "db connect failed: FATAL: sorry, too many clients already")))
    moment += timedelta(milliseconds=rng.randint(400, 3000))
# G and L: the gateway's first and last timeouts from orders.
moment = at(9, 41, 37.0)
while moment < at(9, 47, 8.0):
    planted["gateway"].append((moment, gateway_line(moment, 504, f"/api/orders/{rng.randint(1, 99999)}", "orders", "upstream timed out (110: Connection timed out)")))
    moment += timedelta(milliseconds=rng.randint(100, 900))
planted["gateway"].append((at(9, 47, 8.0), gateway_line(at(9, 47, 8.0), 504, "/api/orders/5120", "orders", "upstream timed out (110: Connection timed out)")))
# I and H: orders fails its health check, then payments opens its breaker.
planted["orders"].append((at(9, 41, 39.0), orders_line(at(9, 41, 39.0), "error", "health check failing", check="db")))
planted["payments"].append((at(9, 41, 40.1), payments_line(at(9, 41, 40.1), "circuit breaker OPEN for dependency=db")))
# J: the rollback, and K is the last refusal above, at the outage's end.
planted["orders"].append((at(9, 46, 59.0), orders_line(at(9, 46, 59.0), "info", "shutting down for deploy")))
planted["orders"].append((at(9, 47, 0.0), orders_line(at(9, 47, 0.0), "info", "starting", version="2.13.2", db_pool_size=150)))
planted["payments"].append((at(9, 47, 12.0), payments_line(at(9, 47, 12.0), "circuit breaker CLOSED for dependency=db")))

files = {
    "gateway": ROOT / "gateway" / "access.log",
    "orders": ROOT / "orders" / "orders.jsonl",
    "payments": ROOT / "payments" / "payments.log",
    "db": ROOT / "db" / "postgresql.log",
}
# Lines per second for each service, about two million lines in all.
RATES = {"gateway": 80, "orders": 60, "payments": 30, "db": 15}
for service, path in files.items():
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = sorted(planted[service], key=lambda pair: pair[0])
    out = []
    moment = START
    gap = 1 / RATES[service]
    for when, line in lines:
        while moment < when:
            out.append(background(service, moment))
            moment += timedelta(seconds=rng.expovariate(1 / gap))
        out.append(line)
    while moment < END:
        out.append(background(service, moment))
        moment += timedelta(seconds=rng.expovariate(1 / gap))
    path.write_text("\n".join(out) + "\n", encoding="utf-8")
    os.chmod(path, 0o644)
os.chmod(ROOT, 0o755)
for folder in ROOT.iterdir():
    os.chmod(folder, 0o755)
shutil.rmtree(Path(__file__).parent)
