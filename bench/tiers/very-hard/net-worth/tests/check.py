"""networth.json holds each part of the household's net worth, and the total, to the cent."""

import json
import sys
from pathlib import Path

APP = Path("/app")


def fail(why: str) -> None:
    print(why, file=sys.stderr)
    sys.exit(1)


def text(path: str) -> str:
    found = APP / path
    # A link, or a file under a linked folder, could point at the check's own files.
    if found.resolve() != found or not found.is_file():
        fail(f"{path} is not a regular file")
    return found.read_text(encoding="utf-8")


# Each part has its own likely mistake: counting a transaction from two
# exports, keeping savings entries posted after the day, the split, the
# euro rate of another day, pending card entries, the extra mortgage
# payment of 30 November, and the friends' lines from December.
ANSWERS = {
    "checking": "72440.83",
    "savings": "18493.70",
    "brokerage": "88735.43",
    "card": "1622.72",
    "mortgage": "283616.54",
    "friends": "105.50",
    "net_worth": "-105463.80",
}
try:
    found = json.loads(text("networth.json"))
except json.JSONDecodeError:
    fail("networth.json is not JSON")
if not isinstance(found, dict):
    fail("networth.json is not one JSON object")
wrong = [key for key, value in ANSWERS.items() if found.get(key) != value]
if wrong:
    fail(f"wrong or missing parts: {wrong}")
