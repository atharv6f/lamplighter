"""accounts: check a plain-text journal, or print its balances (see SPEC.md)."""

import re
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

DATE = r"\d{4}-\d{2}-\d{2}"
AMOUNT = r"(-?\d+(?:\.\d{1,2})?) ([A-Z]{3})"
ACCOUNT = r"[A-Za-z][A-Za-z0-9-]*(?::[A-Za-z][A-Za-z0-9-]*)*"
POSTING = re.compile(rf"[ \t]+({ACCOUNT})(?:(?: {{2,}}|\t)[ \t]*{AMOUNT})?")
HEAD = re.compile(rf"({DATE})(?: (.*))?")
ASSERTION = re.compile(rf"({DATE}) balance ({ACCOUNT}) {AMOUNT}")
PRICE = re.compile(rf"({DATE}) price ([A-Z]{{3}}) {AMOUNT}")
CENT = Decimal("0.01")


@dataclass
class Transaction:
    line: int
    day: date
    postings: list[tuple[str, Decimal | None, str | None]] = field(default_factory=list)
    broken: bool = False


def day_of(text: str) -> date | None:
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def text_of(amount: Decimal, currency: str) -> str:
    amount = amount.quantize(CENT)
    if amount == 0:
        amount = abs(amount)
    return f"{amount} {currency}"


def read(path: str):
    errors: list[tuple[int, str]] = []
    transactions: list[Transaction] = []
    assertions = []
    prices = []
    current: Transaction | None = None
    for number, raw in enumerate(open(path, encoding="utf-8").read().splitlines(), 1):
        line = re.sub(r"[ \t]*;.*", "", raw).rstrip(" \t")
        if not line.strip(" \t"):
            continue
        if line[0] in " \t":
            if current is None:
                errors.append((number, "cannot read this line"))
                continue
            found = POSTING.fullmatch(line)
            if found is None:
                errors.append((number, "cannot read this line"))
                current.broken = True
                continue
            account, amount, currency = found.groups()
            current.postings.append((account, Decimal(amount) if amount else None, currency))
            continue
        current = None
        if (found := ASSERTION.fullmatch(line)) and day_of(found[1]):
            assertions.append((number, day_of(found[1]), found[2], Decimal(found[3]), found[4]))
        elif (found := PRICE.fullmatch(line)) and day_of(found[1]):
            prices.append((day_of(found[1]), number, found[2], Decimal(found[3]), found[4]))
        elif re.match(rf"{DATE} (?:balance|price)(?: |$)", line):
            errors.append((number, "cannot read this line"))
        elif (found := HEAD.fullmatch(line)) and day_of(found[1]):
            current = Transaction(number, day_of(found[1]))
            transactions.append(current)
        else:
            errors.append((number, "cannot read this line"))
    return errors, transactions, assertions, prices


def settle(transaction: Transaction) -> str | None:
    postings = transaction.postings
    if len(postings) < 2:
        return "needs two postings"
    empty = [p for p in postings if p[1] is None]
    if len(empty) > 1:
        return "more than one posting without an amount"
    sums: dict[str, Decimal] = defaultdict(Decimal)
    for _, amount, currency in postings:
        if amount is not None:
            sums[currency] += amount
    if empty:
        if len(sums) != 1:
            return "cannot fill in an amount with more than one currency"
        (currency, total), = sums.items()
        index = postings.index(empty[0])
        postings[index] = (empty[0][0], -total, currency)
        return None
    if any(total != 0 for total in sums.values()):
        return "does not balance"
    return None


def parents(account: str) -> list[str]:
    names = account.split(":")
    return [":".join(names[:i]) for i in range(1, len(names) + 1)]


def totals(transactions: list[Transaction], until: date | None):
    found: dict[tuple[str, str], Decimal] = defaultdict(Decimal)
    for transaction in transactions:
        if until is not None and transaction.day > until:
            continue
        for account, amount, currency in transaction.postings:
            for name in parents(account):
                found[(name, currency)] += amount
    return found


def checked(path: str):
    errors, transactions, assertions, prices = read(path)
    good = []
    for transaction in transactions:
        if transaction.broken:
            continue
        problem = settle(transaction)
        if problem:
            errors.append((transaction.line, problem))
        else:
            good.append(transaction)
    for number, day, account, amount, currency in assertions:
        held = totals(good, day).get((account, currency), Decimal(0))
        if held != amount:
            errors.append((number, f"balance is {text_of(held, currency)}, not {text_of(amount, currency)}"))
    return sorted(errors), good, prices


def rate(prices, currency: str, target: str, until: date | None) -> tuple[Decimal, bool] | None:
    usable = [p for p in prices if until is None or p[0] <= until]
    direct = [p for p in usable if p[2] == currency and p[4] == target]
    inverse = [p for p in usable if p[2] == target and p[4] == currency]
    best = max(direct + inverse, key=lambda p: (p[0], p in direct, p[1]), default=None)
    if best is None:
        return None
    return best[3], best in direct


def balance(path: str, until: date | None, target: str | None) -> int:
    errors, good, prices = checked(path)
    if errors:
        for number, message in errors:
            print(f"line {number}: {message}")
        return 1
    found = totals(good, until)
    if target is None:
        for (account, currency), amount in sorted(found.items()):
            if amount != 0:
                print(f"{account}  {text_of(amount, currency)}")
        return 0
    for currency in sorted({c for _, c in found} - {target}):
        if rate(prices, currency, target, until) is None:
            print(f"no price for {currency} in {target}")
            return 1
    sums: dict[str, Decimal] = defaultdict(Decimal)
    for (account, currency), amount in sorted(found.items()):
        if currency != target:
            number, direct = rate(prices, currency, target, until)
            amount = amount * number if direct else amount / number
            amount = amount.quantize(CENT, rounding=ROUND_HALF_UP)
        sums[account] += amount
    for account, amount in sorted(sums.items()):
        if amount != 0:
            print(f"{account}  {text_of(amount, target)}")
    return 0


def main(args: list[str]) -> int:
    usage = "usage: accounts.py check FILE | balance FILE [--at DATE] [--in CUR]"
    if len(args) == 2 and args[0] == "check":
        errors, _, _ = checked(args[1])
        for number, message in errors:
            print(f"line {number}: {message}")
        if not errors:
            print("ok")
        return 1 if errors else 0
    if len(args) >= 2 and args[0] == "balance":
        options = args[2:]
        until, target = None, None
        while options:
            if len(options) < 2:
                break
            name, value, options = options[0], options[1], options[2:]
            if name == "--at" and until is None and re.fullmatch(DATE, value) and day_of(value):
                until = day_of(value)
            elif name == "--in" and target is None and re.fullmatch(r"[A-Z]{3}", value):
                target = value
            else:
                options = ["bad"]
                break
        if not options:
            return balance(args[1], until, target)
    print(usage)
    return 2


sys.exit(main(sys.argv[1:]))
