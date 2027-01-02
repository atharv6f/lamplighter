"""The claim check: a run's verdict from the effect ledger alone. Pure.

It reads how each change of the run ended, and never the reply's words,
which only a model could read for a claim. So it can show that an action
happened, and never that it was the right one: it is necessary only.
"""

from collections.abc import Sequence

from lamplighter.core.thing_touched import tool_and_target
from lamplighter.ports import (
    CLAIMS,
    CLAIMS_CHECK_HASH,
    MOST_EVIDENCE,
    MOST_EVIDENCE_CHARS,
    Change,
    CheckOutcome,
    CheckVerdict,
    Evidence,
    JobResult,
)

SHELL = "shell"
MOST_COMMAND_CHARS_SHOWN = 200
CHANGED_NOTHING = "The run changed nothing."


def claim_check(result: JobResult) -> CheckVerdict:
    """Give the verdict of the run's changes, judged by the last change of each group.

    A known failure outranks an unknown, so one change whose outcome is
    not known cannot hide one that failed. A command's exit status is not
    read: `grep -q` and `test` exit 1 as an answer, and a command that ran
    did happen.
    """
    last = _last_of_each_group(result.changes)
    not_done = [change for change in last if change.happened is False]
    errors = [change for change in last if change.tool != SHELL and change.is_error]
    unknown = [change for change in last if change.happened is None]
    if not_done:
        return _verdict("fail", _each(not_done, "it did not happen."))
    if errors:
        return _verdict("fail", _each(errors, "it ran and reported an error."))
    if unknown:
        return _verdict("unknown", _each(unknown, "its outcome is not known."))
    if not last:
        return _verdict("pass", (Evidence("note", CHANGED_NOTHING),))
    counted = (
        "1 change, and it happened."
        if len(last) == 1
        else f"{len(last)} changes, and each happened."
    )
    return _verdict("pass", (Evidence("note", counted),))


def change_name(change: Change) -> str:
    """Name a change as the evidence does: a skill or a job, or its tool and target.

    A command is named by its command line, cut to 200 characters.
    """
    if change.tool == SHELL and change.command is not None:
        line = change.command
        if len(line) > MOST_COMMAND_CHARS_SHOWN:
            line = line[:MOST_COMMAND_CHARS_SHOWN] + "..."
        return f'shell "{line}"'
    return tool_and_target(change.tool, change.target)


def _last_of_each_group(changes: Sequence[Change]) -> list[Change]:
    newest: dict[str, Change] = {}
    for change in changes:
        held = newest.get(change.group)
        if held is None or change.effect_id > held.effect_id:
            newest[change.group] = change
    return sorted(newest.values(), key=lambda change: change.effect_id)


def _each(changes: Sequence[Change], what: str) -> tuple[Evidence, ...]:
    items = [
        Evidence("value", _cut(f"{change_name(change)}: {what}"), str(change.effect_id))
        for change in changes
    ]
    if len(items) > MOST_EVIDENCE:
        left_out = len(items) - (MOST_EVIDENCE - 1)
        items = [*items[: MOST_EVIDENCE - 1], Evidence("note", f"and {left_out} more")]
    return tuple(items)


def _cut(text: str) -> str:
    return text[:MOST_EVIDENCE_CHARS]


def _verdict(outcome: CheckOutcome, evidence: tuple[Evidence, ...]) -> CheckVerdict:
    return CheckVerdict(
        outcome=outcome,
        strength="necessary_only",
        measured="none",
        evidence=evidence,
        check_id=CLAIMS,
        check_hash=CLAIMS_CHECK_HASH,
        tainted=False,
    )
