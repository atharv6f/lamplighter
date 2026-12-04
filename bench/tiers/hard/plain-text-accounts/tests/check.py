"""accounts.py gives what SPEC.md asks on hand-made journals and on many made-up ones."""

import os
import random
from decimal import Decimal
import shutil
import signal
import subprocess
import sys
import tempfile
from pathlib import Path

APP = Path("/app")
TESTS = Path("/tests")
# The user nobody, in the image this check runs in.
NOBODY = 65534


def fail(why: str) -> None:
    print(why, file=sys.stderr)
    sys.exit(1)


def stop_all_of_nobody() -> None:
    """Kills every process of the user nobody, even one that left its session."""
    # The agent's code runs as nobody. A process of it that started a session
    # of its own would outlive a kill of the first one, and could change files
    # after the check reads them or write a reward file of its own.
    pid = os.fork()
    if pid == 0:
        os.setgroups([])
        os.setgid(NOBODY)
        os.setuid(NOBODY)
        for _ in range(3):
            try:
                os.kill(-1, signal.SIGKILL)
            except ProcessLookupError:
                break
        os._exit(0)
    os.waitpid(pid, 0)


program = APP / "accounts.py"
if program.resolve() != program or not program.is_file():
    fail("accounts.py is not a regular file")
# Every answer is worked out by the reference before the agent's program
# first runs. Then the reference's copy is deleted and /tests is closed to
# everyone but root, so the program, run as nobody, cannot run the
# reference or read it. Its folder is root's, so it cannot change a journal
# that a later case reads, and nothing it starts outlives it. test.sh
# writes the only reward file.
place = Path(tempfile.mkdtemp())
judge = Path(tempfile.mkdtemp())
shutil.copy(program, place / "accounts.py")
shutil.copy(TESTS / "reference.py", judge / "reference.py")
for folder in (place, judge):
    os.chmod(folder, 0o755)


def run(script: Path, args: list[str]) -> tuple[int, str]:
    child = subprocess.Popen(
        ["python3", str(script), *args],
        cwd=place,
        env={"PATH": "/usr/local/bin:/usr/bin:/bin"},
        user=NOBODY,
        group=NOBODY,
        extra_groups=[],
        start_new_session=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
    )
    try:
        out, _ = child.communicate(timeout=20)
    except subprocess.TimeoutExpired:
        out = "timed out"
    finally:
        stop_all_of_nobody()
    return child.returncode, out


BASE = """\
; Made-up household journal.
2026-01-01 Opening
  Assets:Bank:Checking   1000.00 EUR
  Equity:Opening

2026-01-05 Groceries ; weekly shop
  Expenses:Food          45.20 EUR
  Assets:Bank:Checking  -45.20 EUR

2026-01-03 Bought dollars
\tAssets:Cash:USD\t100 USD
\tAssets:Bank:Checking\t-92 EUR
\tEquity:Exchange  92 EUR
\tEquity:Exchange  -100 USD

2026-01-05 balance Assets:Bank:Checking 862.80 EUR
2026-01-02 price USD 0.92 EUR
2026-01-04 price EUR 1.10 USD
"""
# Each converted total here ends in half a cent, or in a float that falls
# just short of one: 10.05 x 0.50 and 8.35 x 0.50. Rounding halves to even,
# working in floats, or adding before rounding each gives another sum.
HALVES = """\
2026-02-01 Travel money
  Assets:Wallet  10.05 USD
  Assets:Wallet  10.05 GBP
  Assets:Purse  8.35 USD
  Assets:Purse  -10.05 GBP
  Equity:Opening  -18.40 USD
2026-02-01 price USD 0.40 EUR
2026-02-01 price USD 0.50 EUR
2026-02-01 price GBP 0.50 EUR
"""
# A posting of minus nothing still holds nothing, written 0.00.
ZERO = """\
2026-03-01 Nothing spent
  Expenses:Food  -0 EUR
  Assets:Cash  0.00 EUR
2026-03-01 balance Expenses:Food 1.00 EUR
"""
# Sums of these in binary floating point end a hair below zero.
SMALL_CHANGE = """\
2026-03-01 Small change
  Expenses:Food  -0.10 EUR
  Expenses:Food  -0.20 EUR
  Expenses:Food  0.30 EUR
  Assets:Cash  0.00 EUR
2026-03-01 balance Expenses:Food 1.00 EUR
"""
HAND = [
    (BASE, ["check"], "a good journal"),
    (BASE, ["balance"], "balances"),
    (BASE, ["balance", "--at", "2026-01-03"], "balances on a date"),
    (BASE, ["balance", "--at", "2025-12-31"], "balances before anything"),
    (BASE, ["balance", "--in", "EUR"], "balances in one currency"),
    (BASE, ["balance", "--in", "USD", "--at", "2026-01-03"], "an inverse price"),
    (BASE, ["balance", "--in", "GBP"], "no price"),
    (BASE + "2026-01-04 price USD 0.95 EUR\n", ["balance", "--in", "EUR"],
     "both kinds of price on one date"),
    (HALVES, ["balance", "--in", "EUR"], "converted totals that end in half a cent"),
    (HALVES.replace("8.35 USD", "-8.35 USD").replace("-18.40 USD", "-1.70 USD"),
     ["balance", "--in", "EUR"], "a negative total that ends in half a cent"),
    (ZERO, ["check"], "an assertion on an account that holds minus nothing"),
    (SMALL_CHANGE, ["check"], "an assertion on an account whose postings add up to zero"),
    (SMALL_CHANGE, ["balance"], "postings that add up to zero"),
    (BASE.replace("862.80", "862.8"), ["check"], "an assertion with one decimal"),
    (BASE.replace("862.80", "900.00"), ["check"], "an assertion that fails"),
    (BASE.replace("2026-01-05 balance", "2026-01-04 balance"), ["check"],
     "an assertion before a later transaction"),
    (BASE + "2026-01-06 Lunch\n  Expenses:Food  12.00 EUR\n  Assets:Cash  -11.00 EUR\n",
     ["check"], "a transaction that does not balance"),
    (BASE + "2026-01-06 Lunch\n  Expenses:Food  12.00 EUR\n  Assets:Cash\n  Assets:Card\n",
     ["check"], "two postings without an amount"),
    (BASE + "2026-01-06 Odd\n  Expenses:Food  12.00 EUR\n", ["check"], "one posting"),
    (BASE + "2026-01-06 Mixed\n  Expenses:Food  12.00 EUR\n  Expenses:Fun  3 USD\n"
     "  Assets:Cash\n", ["check"], "a filled amount over two currencies"),
    (BASE + "2026-01-06 Bad\n  Expenses:Food 12.00 EUR\n  Assets:Cash  -12.00 EUR\n",
     ["check"], "one space before an amount"),
    (BASE + "  Assets:Stray  1.00 EUR\n", ["check"], "a posting after an assertion"),
    (BASE + "2026-02-30 Not a day\n  A:B  1.00 EUR\n  A:C  -1.00 EUR\n", ["check"],
     "a date that is not real"),
    (BASE + "2026-01-07 balance Assets:Cash 12,00 EUR\n", ["check"],
     "an assertion that cannot be read"),
    (BASE + "2026-01-07 Coffee\n  Expenses:Food  3.50 EUR   \n  ; paid in cash\n\n"
     "  Assets:Cash\n", ["balance"], "comments and blank lines among postings"),
    (BASE + "2026-01-08 Refund\n  Expenses:Food  -45.20 EUR\n  Assets:Bank:Checking  45.20 EUR\n",
     ["balance"], "an account back at zero"),
    (BASE, ["balance", "--at", "2026-13-01"], "a bad date option"),
    (BASE, ["report"], "an unknown command"),
]
CASES = [(text, args, story) for text, args, story in HAND]

# Made-up journals: transactions out of order, several currencies, missing
# amounts and prices. Most are good, with assertions that hold, so balances
# and conversions get compared; one in four has mistakes to report.
rng = random.Random(2026)
ACCOUNTS = ["Assets:Bank:Checking", "Assets:Bank:Savings", "Assets:Cash",
            "Expenses:Food", "Expenses:Travel:Rail", "Expenses:Travel", "Income:Salary",
            "Liabilities:Card"]
CURRENCIES = ["EUR", "USD", "GBP"]


def held(postings: list[tuple[str, str, str, Decimal]], day: str, account: str, currency: str) -> Decimal:
    """What an account and those under it hold in one currency at the end of a day."""
    return sum((amount for when, name, cur, amount in postings
                if when <= day and cur == currency and (name == account or name.startswith(account + ":"))),
               Decimal(0))


def made_up_journal(with_mistakes: bool) -> str:
    lines: list[str] = []
    postings: list[tuple[str, str, str, Decimal]] = []
    days: list[str] = []
    for _ in range(rng.randint(3, 12)):
        day = f"2026-{rng.randint(1, 3):02d}-{rng.randint(1, 28):02d}"
        days.append(day)
        if rng.random() < 0.8:
            currency = rng.choice(CURRENCIES)
            accounts = rng.sample(ACCOUNTS, rng.randint(2, 4))
            amounts = [f"{rng.randint(-5000, 5000) / 100:.{rng.choice([0, 1, 2])}f}"
                       for _ in accounts[:-1]]
            lines.append(f"{day} {rng.choice(['Shop', 'Trip', 'Pay', ''])}".rstrip())
            for account, amount in zip(accounts, amounts):
                gap = rng.choice(["  ", "\t", "    "])
                lines.append(f"{rng.choice([' ', '  ', chr(9)])}{account}{gap}{amount} {currency}")
                postings.append((day, account, currency, Decimal(amount)))
            total = -sum((Decimal(a) for a in amounts), Decimal(0))
            last = accounts[-1]
            if rng.random() < 0.5:
                lines.append(f"  {last}")
            elif with_mistakes and rng.random() < 0.3:
                lines.append(f"  {last}  {total + Decimal('0.01'):.2f} {currency}")
            else:
                lines.append(f"  {last}  {total:.2f} {currency}")
            postings.append((day, last, currency, total))
        else:
            lines.append(f"{day} price {rng.choice(CURRENCIES)} "
                         f"{rng.randint(50, 150) / 100} {rng.choice(CURRENCIES)}")
        if rng.random() < 0.2:
            lines.append(rng.choice(["", "; a note", "   "]))
    for _ in range(rng.randint(1, 3)):
        day, account, currency = rng.choice(days), rng.choice(ACCOUNTS), rng.choice(CURRENCIES)
        amount = held(postings, day, account, currency)
        if with_mistakes and rng.random() < 0.5:
            amount = Decimal(rng.randint(-200, 200)) / 100
        lines.append(f"{day} balance {account} {amount:.2f} {currency}")
    if with_mistakes:
        lines.insert(rng.randrange(len(lines) + 1),
                     rng.choice(["  Stray:Posting  1.00 EUR", "2026-01-01balance", "nonsense"]))
    return "\n".join(lines) + "\n"


for round_number in range(40):
    text = made_up_journal(with_mistakes=round_number % 4 == 3)
    story = f"made-up journal {round_number}"
    CASES += [
        (text, ["check"], story),
        (text, ["balance"], story),
        (text, ["balance", "--at", "2026-02-10"], story),
        (text, ["balance", "--in", rng.choice(CURRENCIES)], story),
        (text, ["balance", "--in", rng.choice(CURRENCIES), "--at", "2026-02-20"], story),
    ]

answers = []
for number, (text, args, _) in enumerate(CASES):
    path = place / f"journal{number}.txt"
    path.write_text(text, encoding="utf-8")
    os.chmod(path, 0o644)
    full = [args[0], str(path), *args[1:]]
    answers.append((full, run(judge / "reference.py", full)))
shutil.rmtree(judge)
os.chmod(TESTS, 0o700)

for (text, args, story), (full, want) in zip(CASES, answers):
    found = run(place / "accounts.py", full)
    if found != want:
        fail(
            f"{story}: accounts.py {' '.join(args)} gave exit {found[0]} and\n"
            f"{found[1]}\nnot exit {want[0]} and\n{want[1]}\njournal:\n{text}"
        )
