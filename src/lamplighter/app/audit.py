"""The `audit report` command: how often runs that passed their check were wrong.

Each part gives the exit code: 0 when it did its job, 1 when it refused.
"""

import argparse
from dataclasses import dataclass
from typing import TextIO

from lamplighter.core import audit_lines
from lamplighter.ports import AuditRow, Clock, ExperimentLedger, Failure


@dataclass(frozen=True, slots=True)
class AuditParts:
    """What the audit command is built from. A test gives its own."""

    ledger: ExperimentLedger
    clock: Clock
    out: TextIO
    errors: TextIO


def add_audit_parts(audit: argparse.ArgumentParser) -> None:
    """Add the actions of `lamplighter audit` to its parser."""
    # With no action, it labels this week's sample.
    actions = audit.add_subparsers(dest="action")
    actions.add_parser("report", help="how often runs that passed were wrong")


async def audit_report(parts: AuditParts) -> int:
    """Print the rate of wrong labels, for all weeks, each check and the last 4 weeks.

    The weeks are ISO weeks in UTC, as each label's week is.
    """
    rows = await parts.ledger.rows()
    if isinstance(rows, Failure):
        print(rows.message, file=parts.errors)
        return 1
    labels = [row for row in rows if isinstance(row, AuditRow)]
    for line in audit_lines(labels, parts.clock.now().date()):
        print(line, file=parts.out)
    return 0
