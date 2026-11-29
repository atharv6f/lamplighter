"""The daily report's section on jobs, from the ledger's rows of the day. Pure."""

from collections import Counter
from collections.abc import Sequence

from lamplighter.ports import OccurrenceRow

# The end states that need a look, each shown on its own line.
_SHOWN = ("refused", "failed", "expired", "delivery_failed")


def jobs_lines(rows: Sequence[OccurrenceRow]) -> list[str]:
    """Give the Jobs section: a count of each state, then each row to look at.

    A day with no rows has no section, so the report of a day with no
    jobs is as it was.
    """
    if not rows:
        return []
    counts = Counter(row.state for row in rows)
    counted = ", ".join(f"{state}: {n}" for state, n in sorted(counts.items()))
    lines = ["Jobs:", f"  {counted}"]
    for row in rows:
        if row.state in _SHOWN:
            why = f": {row.reason}" if row.reason else ""
            lines.append(f"  {row.key} {row.state}{why}")
    return lines
