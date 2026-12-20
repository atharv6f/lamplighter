"""The service's rules for the form of the values a client sends, as a table.

The app's tests read `value_rules.json` beside this file, so they can check
that what the app builds has the form the service takes, without the
service in the test. Each rule's pattern is written here a second time,
apart from the service's own check, and a test runs both over the same
values, so the table cannot drift from the service while the tests pass.
The contract is not changed: it names each value's type but not its form.

    uv run python -m tests.owner_link.value_rules_table   # write the file again
"""

import json
import re
import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from lamplighter.ports import is_hash, is_id, is_job_id, is_time_text

TABLE = Path(__file__).resolve().parent / "value_rules.json"


def _is_day(text: str) -> bool:
    # The link reads a day as `record.day` does: the plain form only, since
    # `fromisoformat` also takes 20261209.
    try:
        return date.fromisoformat(text).isoformat() == text
    except ValueError:
        return False


@dataclass(frozen=True, slots=True)
class Rule:
    """The form one kind of value must have, and the service's own check of it."""

    name: str
    pattern: str
    doc: str
    types: tuple[str, ...]
    check: Callable[[str], bool]
    # A pattern can only say the shape: 2026-02-30 has the shape of a day.
    real_date: bool = False


RULES = (
    Rule(
        "id",
        r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}",
        "A session's or run's id: 1 to 64 of letters, digits, _ and -, "
        "a letter or digit first.",
        ("SessionId", "RunId", "WorkspaceId"),
        is_id,
    ),
    Rule(
        "job_id",
        r"[a-z][a-z0-9-]{0,39}",
        "A job's id: 1 to 40 of small letters, digits and -, a letter first. "
        "The jobs file refuses a job whose id does not fit.",
        ("JobId",),
        is_job_id,
    ),
    Rule(
        "hash",
        r"[0-9a-f]{64}",
        "A SHA-256, as 64 small hex digits.",
        ("Hash",),
        is_hash,
    ),
    Rule(
        "time",
        r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{3}Z",
        "A moment in UTC with milliseconds and a Z, on a day that exists: "
        "2026-12-09T22:15:04.000Z.",
        ("Time",),
        is_time_text,
        real_date=True,
    ),
    Rule(
        "day",
        r"[0-9]{4}-[0-9]{2}-[0-9]{2}",
        "A day that exists, written 2026-12-09.",
        ("Day",),
        _is_day,
        real_date=True,
    ),
)


def table() -> dict[str, object]:
    """Give the table as the app's tests read it."""
    return {
        "rules": [
            {
                "name": rule.name,
                "pattern": rule.pattern,
                "doc": rule.doc,
                "types": list(rule.types),
                "real_date": rule.real_date,
            }
            for rule in RULES
        ]
    }


def text_of_table() -> str:
    """Give the file's text, as written."""
    return json.dumps(table(), indent=2, ensure_ascii=False) + "\n"


def fits(rule: Rule, text: str) -> bool:
    """Say whether the text fits the rule as the table writes it."""
    return re.fullmatch(rule.pattern, text) is not None


def main() -> int:
    """Write the table's file."""
    TABLE.write_text(text_of_table(), encoding="utf-8")
    print(f"Wrote {TABLE}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
