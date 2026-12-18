"""The footer under every reply: its verdict, what the run changed, and undo. Pure.

Each line is in square brackets, and every line is built from the saved
verdict, the effect ledger and the copy's save, never from the model's
words. So a reply that says it moved 12 files sits right above a footer
that lists 9.
"""

import re
from collections.abc import Sequence

from lamplighter.core.claim_check import SHELL
from lamplighter.ports import CLAIMS, Change, CheckVerdict

MOST_PHRASES = 10
MOST_EVIDENCE_LINE = 300
MORE_IN_THE_LOG = " (more in the log)"
_WHITE = re.compile(r"\s+")
_VERBS = {"write_file": "wrote", "edit_file": "edited"}
_CHECK_MARK = "[Check: "


def with_footer(
    text: str, verdict: CheckVerdict, changes: Sequence[Change], under: Sequence[str]
) -> str:
    """Give the text with a blank line and the footer after it."""
    return f"{text}\n\n{footer(verdict, changes, under)}"


def without_footer(text: str) -> str:
    """Give a delivered reply without the footer `with_footer` put under it.

    A text with no footer is given back whole.
    """
    return split_footer(text)[0]


def split_footer(text: str) -> tuple[str, str | None]:
    """Give a delivered reply's words, and the footer under them or None.

    The footer holds no blank line and starts with its check line, so the
    model's words are what comes before the last blank line.
    """
    words, gap, under = text.rpartition("\n\n")
    if gap and under.startswith(_CHECK_MARK):
        return words, under
    return text, None


def footer(
    verdict: CheckVerdict, changes: Sequence[Change], under: Sequence[str]
) -> str:
    """Give the footer's lines: the check, its evidence, what was changed, and more.

    The evidence line is there only for a fail or an unknown, and the
    changes line only when a change of the run happened. `under` are the
    lines that come last: the Undo and Cannot undo lines, worked out with
    the undoer, which this pure code cannot call, then the line of a
    coding session's copy.
    """
    lines = [_check_line(verdict)]
    if verdict.outcome != "pass":
        lines.append(f"[{evidence_line(verdict)}]")
    changed = changed_phrases(changes)
    if changed:
        lines.append(f"[Changed: {changed}.]")
    lines.extend(under)
    return "\n".join(lines)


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


def _check_line(verdict: CheckVerdict) -> str:
    strength = "verifies" if verdict.strength == "verifies" else "necessary only"
    measured = ""
    if verdict.check_id != CLAIMS:
        if verdict.measured == "missed":
            measured = ", its planted cases missed some"
        elif verdict.measured == "none":
            measured = ", not measured"
    tainted = ", read the reply" if verdict.tainted else ""
    return (
        f"{_CHECK_MARK}{verdict.outcome}, {verdict.check_id}, {strength}"
        f"{measured}{tainted}.]"
    )


def _phrase(change: Change) -> str:
    verb = _VERBS.get(change.tool) or change.tool
    return one_line(f"{verb} {change.target}")


def _commands(n: int) -> str:
    return "ran 1 command" if n == 1 else f"ran {n} commands"
