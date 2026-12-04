#!/bin/bash
set -eu
cd /app
python3 - <<'PY'
import csv
import json
import re
import tomllib
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

DAY = date(2026, 11, 29)


def cents(value):
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def number(text):
    return Decimal(text.replace(",", "").replace("$", "").strip() or "0")


# Checking: the opening balance, then each transaction once.
opening = number(Path("checking/opening.txt").read_text().split(":")[1])
seen = {}
for path in sorted(Path("checking").glob("export-*.csv")):
    for row in csv.DictReader(path.open()):
        when = datetime.strptime(row["Date"], "%m/%d/%Y").date()
        seen[row["Transaction ID"]] = (when, number(row["Credit"]) - number(row["Debit"]))
checking = opening + sum(amount for when, amount in seen.values() if when <= DAY)

# Savings: the ledger balance less what was posted after the day.
ofx = Path("savings.ofx").read_text()
ledger = Decimal(re.search(r"<LEDGERBAL>\s*<BALAMT>([-\d.]+)", ofx).group(1))
later = Decimal(0)
for posted, amount in re.findall(r"<DTPOSTED>(\d{8})\S*\s*<TRNAMT>([-\d.]+)", ofx):
    if datetime.strptime(posted, "%Y%m%d").date() > DAY:
        later += Decimal(amount)
savings = ledger - later

# Brokerage: shares by symbol, the split, and the last close on or before the day.
splits = {row["symbol"]: (date.fromisoformat(row["date"]), int(row["ratio"].split(":")[0]))
          for row in csv.DictReader(open("brokerage/splits.csv"))}
shares = {}
for row in csv.DictReader(open("brokerage/trades.csv")):
    when = date.fromisoformat(row["date"])
    if when > DAY:
        continue
    count = Decimal(row["shares"]) * (1 if row["action"] == "BUY" else -1)
    split = splits.get(row["symbol"])
    if split and when < split[0] <= DAY:
        count *= split[1]
    shares[row["symbol"]] = shares.get(row["symbol"], Decimal(0)) + count
last = {}
for row in csv.DictReader(open("brokerage/prices.csv")):
    when = date.fromisoformat(row["date"])
    if when <= DAY and (row["symbol"] not in last or when > last[row["symbol"]][0]):
        last[row["symbol"]] = (when, Decimal(row["close"]), row["currency"])
rates = {date.fromisoformat(r["date"]): Decimal(r["usd_per_eur"]) for r in csv.DictReader(open("brokerage/eur_usd.csv"))}
brokerage = Decimal(0)
for symbol, held in shares.items():
    when, close, currency = last[symbol]
    worth = held * close * (rates[when] if currency == "EUR" else 1)
    brokerage += cents(worth)

# Card: the statement plus posted entries after it.
card_file = json.loads(Path("card.json").read_text())
closing = date.fromisoformat(card_file["statement"]["closing_date"])
card = Decimal(card_file["statement"]["balance"]) + sum(
    Decimal(entry["amount"]) for entry in card_file["activity"]
    if entry["status"] == "posted" and closing < date.fromisoformat(entry["date"]) <= DAY)

# Mortgage: month by month from the first payment.
loan = tomllib.loads(Path("mortgage.toml").read_text())
balance, rate, payment = (Decimal(loan[k]) for k in ("principal", "annual_rate", "monthly_payment"))
extras = [(date.fromisoformat(r["date"]), Decimal(r["amount"])) for r in csv.DictReader(open("mortgage_extra.csv"))]
events = []
due = loan["first_payment"]
while due <= DAY:
    events.append((due, 0, None))
    due = date(due.year + due.month // 12, due.month % 12 + 1, loan["payment_day"])
events += [(when, 1, amount) for when, amount in extras if when <= DAY]
for when, kind, amount in sorted(events):
    if kind == 0:
        balance -= payment - cents(balance * rate / 12)
    else:
        balance -= amount

# Friends: each line's direction, by its words.
friends = Decimal(0)
for line in Path("iou.txt").read_text().splitlines():
    if not line.strip():
        continue
    when = date.fromisoformat(line.split()[0])
    amount = Decimal(re.search(r"\b(\d+(?:\.\d+)?)\b", line[10:]).group(1))
    if when > DAY:
        continue
    words = line[10:]
    if re.search(r"\blent\b", words) or re.search(r"\bpaid \w+ back\b", words):
        friends += amount
    elif re.search(r"\bborrowed\b", words) or re.search(r"\bpaid back\b", words):
        friends -= amount
    else:
        raise SystemExit(f"cannot read: {line}")

parts = {"checking": checking, "savings": savings, "brokerage": brokerage, "card": card,
         "mortgage": balance, "friends": friends}
parts["net_worth"] = checking + savings + brokerage + friends - card - balance
answer = {key: f"{cents(value):.2f}" for key, value in parts.items()}
Path("networth.json").write_text(json.dumps(answer, indent=2) + "\n")
print(json.dumps(answer, indent=2))
PY
