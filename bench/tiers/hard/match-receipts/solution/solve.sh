#!/bin/bash
set -eu
cd /app
python3 - <<'PY'
import csv
import itertools
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

shops = {}
for line in Path("shops.txt").read_text().splitlines():
    if "=" in line and not line.startswith("#"):
        bank, name = (part.strip() for part in line.split("="))
        shops[bank] = name


def edits(a, b):
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        prev, row[0] = row[0], i
        for j, y in enumerate(b, 1):
            prev, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, prev + (x != y))
    return row[-1]


def shop_of(typed):
    typed = typed.lower()
    found = [n for n in shops.values() if typed.startswith(n.lower()) or edits(typed, n.lower()) <= 2]
    assert len(found) == 1, (typed, found)
    return found[0]


def when(text):
    for form in ("%Y-%m-%d", "%d/%m/%y", "%d %b %Y"):
        try:
            return datetime.strptime(text, form).date()
        except ValueError:
            pass
    raise ValueError(text)


receipts = [
    (row["receipt"], when(row["date"]), shop_of(row["shop"]), Decimal(row["total"].lstrip("£")))
    for row in csv.DictReader(open("receipts.csv", encoding="utf-8"))
]
lines = []
for row in csv.DictReader(open("statement.csv")):
    shop = next((n for b, n in shops.items() if row["description"].startswith(b)), None)
    lines.append((row["id"], date.fromisoformat(row["posted"]), shop, Decimal(row["amount"])))
cash = set()
for line in Path("ledger.txt").read_text().splitlines():
    if line.startswith("#"):
        continue
    day, month, shop, amount, how = line.split()
    if how == "cash":
        cash.add((datetime.strptime(f"{day} {month} 2026", "%d %b %Y").date(), shop, Decimal(amount)))

taken = set()
paid = {}
for rid, day, shop, total in sorted(receipts, key=lambda r: (r[1], r[0])):
    fits = [l for l in lines if l[0] not in taken and l[2] == shop and timedelta(0) <= l[1] - day <= timedelta(days=3)]
    choice = None
    for size in (1, 2):
        options = [c for c in itertools.combinations(fits, size) if sum(l[3] for l in c) == -total]
        if options:
            choice = min(options, key=lambda c: (sorted(l[1] for l in c), sorted(l[0] for l in c)))
            break
    if choice:
        ids = sorted(l[0] for l in choice)
        taken |= set(ids)
        paid[rid] = "+".join(ids)
    elif (day, shop, total) in cash:
        paid[rid] = "cash"
    else:
        paid[rid] = "none"
with open("matches.csv", "w") as f:
    f.write("receipt,paid_by\n")
    for rid, *_ in receipts:
        f.write(f"{rid},{paid[rid]}\n")
Path("unmatched.txt").write_text("".join(f"{l[0]}\n" for l in lines if l[0] not in taken))
PY
