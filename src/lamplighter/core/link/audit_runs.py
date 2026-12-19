"""The runs of the week's audit as the link sends them, and the week's day. Pure."""

import dataclasses
from datetime import date, timedelta

from lamplighter.core.audit_sample import AuditedRun
from lamplighter.core.link.marked_text import marked_up_to_limit
from lamplighter.ports import Answer
from lamplighter.ports import owner_records as records


def audit_run(
    run: records.Run, audited: AuditedRun, label: Answer | None
) -> records.AuditRun:
    """Give one run of the sample: its record, the message that started it, its reply.

    The reply is the text as it was delivered, the footer the harness
    adds included, so it is marked as the model's. Both texts are cut to
    the link's limit on a text, so ten long replies cannot make the
    answer too long to send. The run's record carries the label too, as
    the fold, which never reads the book of labels, leaves it out.
    """
    first = audited.first_message
    source: records.TextSource = "outside" if audited.first_outside else "you"
    return records.AuditRun(
        run=dataclasses.replace(run, label=label),
        first_message=None
        if first is None
        else marked_up_to_limit(first, source, None),
        reply=marked_up_to_limit(audited.reply, "model", None),
        label=label,
    )


def week_of(day: date) -> records.Day:
    """Give the Monday that starts the ISO week the day is in."""
    return (day - timedelta(days=day.weekday())).isoformat()
