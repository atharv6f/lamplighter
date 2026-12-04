"""The report a repair's reply carries of the attempts before it. Pure.

It comes between the reply and its footer. Each earlier attempt has its
verdict and its first evidence item, made one line as the footer's is,
and what it changed. So the one reply that reaches you shows every
attempt the check failed, and what each of them did.
"""

from collections.abc import Sequence

from lamplighter.core.attempts import Attempt
from lamplighter.core.reply_footer import changed_phrases, evidence_line
from lamplighter.core.run_changes import changes_of_replies
from lamplighter.ports import Effect

REPORT_LINE = "[Earlier attempts of this job:]"


def attempts_report(
    earlier: Sequence[Attempt], effects: Sequence[Effect], last_done: bool
) -> str:
    """Give the report of the earlier attempts, oldest first.

    `effects` are the session's rows. `last_done` says the attempt that
    carries the report ended `done`: when it did not, the reply of the
    newest held attempt follows the report, without its footer, so a
    result a repair could not better is not lost to you.
    """
    lines = [REPORT_LINE]
    for attempt in earlier:
        verdict = attempt.verdict
        lines.append(
            f"[{_name(attempt.attempt)}: {verdict.outcome}. {evidence_line(verdict)}]"
        )
        changed = changed_phrases(changes_of_replies(attempt.replies, effects))
        if changed:
            lines.append(f"[Changed: {changed}.]")
    held = [(each.attempt, each.held) for each in earlier if each.held is not None]
    if not last_done and held:
        attempt, text = held[-1]
        whose = "the first attempt" if attempt == 0 else f"repair {attempt}"
        lines.append(f"[The reply of {whose}, which was held:]")
        lines.append(text)
    return "\n".join(lines)


def _name(attempt: int) -> str:
    return "First attempt" if attempt == 0 else f"Repair {attempt}"
