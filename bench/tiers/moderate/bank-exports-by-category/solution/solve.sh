#!/bin/bash
set -eu
cd /app
python3 - <<'PY'
import csv
from collections import defaultdict
from datetime import datetime
from decimal import Decimal

rules = []
for line in open("rules.txt", encoding="utf-8"):
    if "->" in line and not line.startswith("#"):
        text, name = line.split("->")
        rules.append((text.strip().lower(), name.strip()))


def category(payee):
    return next((name for text, name in rules if text in payee.lower()), "other")


rows = []
with open("exports/checking.csv", encoding="utf-8-sig", newline="") as f:
    for row in csv.DictReader(f):
        when = datetime.strptime(row["Date"], "%d/%m/%Y")
        rows.append((when, row["Description"], Decimal(row["Amount"])))
with open("exports/card.csv", encoding="cp1252", newline="") as f:
    for row in csv.DictReader(f, delimiter=";"):
        when = datetime.strptime(row["Booking date"], "%Y-%m-%d")
        out = Decimal(row["Debit"].replace(",", ".") or "0")
        into = Decimal(row["Credit"].replace(",", ".") or "0")
        rows.append((when, row["Text"], into - out))
totals = defaultdict(Decimal)
for when, payee, amount in rows:
    name = category(payee)
    if name != "transfer":
        totals[(f"{when:%Y-%m}", name)] += amount
with open("totals.csv", "w") as f:
    f.write("month,category,total\n")
    for month, name in sorted(totals):
        f.write(f"{month},{name},{totals[(month, name)]:.2f}\n")
PY
