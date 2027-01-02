"""The footer under a reply: how its run came out, what it changed, and undo. Pure.

A plain answer gets no footer. Each line is in square brackets, and every
line is built from the saved verdict, the effect ledger and the copy's
save, never from the model's words. So a reply that says it moved 12
files sits right above a footer that lists 9.
"""

import re
from collections.abc import Sequence

from lamplighter.core.claim_check import SHELL
from lamplighter.core.thing_touched import tool_and_target
from lamplighter.ports import CLAIMS, TESTS_PREFIX, Change, CheckVerdict

MOST_PHRASES = 10
MOST_EVIDENCE_LINE = 300
MORE_IN_THE_LOG = " (more in the log)"
NOTHING_CHANGED = (
    "[Nothing was changed: the record of this run holds no change, whatever the"
    " reply says.]"
)
_WHITE = re.compile(r"\s+")
_VERBS = {"write_file": "wrote", "edit_file": "edited"}


def with_footer(text: str, footer: str | None) -> str:
    """Give the text as it is sent: a blank line and the footer after it, if any."""
    return text if footer is None else f"{text}\n\n{footer}"


def above_footer(text: str, footer: str | None) -> str:
    """Give a sent reply's text without the footer saved with it."""
    return text if footer is None else text.removesuffix(f"\n\n{footer}")


def footer_of(
    verdict: CheckVerdict | None,
    differs: bool,
    changes: Sequence[Change],
    under: Sequence[str],
) -> str | None:
    """Give the footer's lines, or None when there is nothing to say.

    `verdict` is None for a run that ended before its check: the notice
    that ended it says why. `differs` says the reply claims a change and
    the record holds none. The changes line is there only when a change of
    the run happened. `under` are the lines that come last: the Undo and
    Cannot undo lines, worked out with the undoer, which this pure code
    cannot call, then the line of a coding session's copy.
    """
    lines: list[str] = []
    result = None if verdict is None else _result_line(verdict)
    if result is not None:
        lines.append(result)
    if differs:
        lines.append(NOTHING_CHANGED)
    changed = changed_phrases(changes)
    if changed:
        lines.append(f"[Changed: {changed}.]")
    lines.extend(under)
    return "\n".join(lines) or None


def evidence_line(verdict: CheckVerdict) -> str:
    """Give the first evidence item as one line, with no bracket of its own.

    It is made one line, so a file the check prints cannot add a line that
    looks like the footer's. It is cut to 300 characters, and marked when
    it was cut or more items exist.
    """
    flat = one_line(verdict.evidence[0].text)
    more = len(verdict.evidence) > 1
    if len(flat) > MOST_EVIDENCE_LINE:
        flat, more = flat[:MOST_EVIDENCE_LINE], True
    return f"{flat}{MORE_IN_THE_LOG}" if more else flat


def one_line(text: str) -> str:
    """Give the text as one line with no square bracket in it.

    Every run of white space is one space, and each square bracket is
    turned round, so the text cannot end a footer line or start a new one.
    """
    flat = _WHITE.sub(" ", text).strip()
    return flat.replace("[", "(").replace("]", ")")


def changed_phrases(changes: Sequence[Change]) -> str:
    """Name each change that happened, oldest first, and every command together.

    The commands are one phrase, placed where the oldest of them is. At
    most 10 phrases are named, and then how many were left out. Empty when
    no change happened. A target is the model's text, so each is made one
    line first.
    """
    phrases: list[str] = []
    command_place: int | None = None
    commands = 0
    for change in changes:
        if change.happened is not True:
            continue
        if change.tool != SHELL:
            phrases.append(_phrase(change))
            continue
        if command_place is None:
            command_place = len(phrases)
            phrases.append("")
        commands += 1
    if command_place is not None:
        phrases[command_place] = _commands(commands)
    named = phrases
    if len(named) > MOST_PHRASES:
        left_out = len(named) - MOST_PHRASES
        named = [*named[:MOST_PHRASES], f"and {left_out} more"]
    return ", ".join(named)


def _result_line(verdict: CheckVerdict) -> str | None:
    # What the check found, or None when it tells you nothing: a pass of the
    # claim check is said by the changes line, and a pass of the tests by
    # the copy's.
    if verdict.outcome == "pass":
        if verdict.check_id == CLAIMS or verdict.check_id.startswith(TESTS_PREFIX):
            return None
        return f"[{_passed(verdict)}]"
    return f"[{_not_passed(verdict)}: {evidence_line(verdict)}]"


def _passed(verdict: CheckVerdict) -> str:
    if verdict.strength == "verifies":
        said = f"Verified by its check, {verdict.check_id}."
    else:
        said = f"Check passed, {verdict.check_id}, which only rules out plain mistakes."
    # A check that read the reply rests on the model's own account.
    return f"{said} The check read the reply." if verdict.tainted else said


def _not_passed(verdict: CheckVerdict) -> str:
    failed = verdict.outcome == "fail"
    if verdict.check_id == CLAIMS:
        return "Change failed" if failed else "Change not confirmed"
    if verdict.check_id.startswith(TESTS_PREFIX):
        return "Tests failed" if failed else "Tests did not finish"
    name = verdict.check_id
    return f"Check failed, {name}" if failed else f"Check inconclusive, {name}"


def _phrase(change: Change) -> str:
    verb = _VERBS.get(change.tool)
    if verb is None:
        return one_line(tool_and_target(change.tool, change.target))
    return one_line(f"{verb} {change.target}")


def _commands(n: int) -> str:
    return "ran 1 command" if n == 1 else f"ran {n} commands"
