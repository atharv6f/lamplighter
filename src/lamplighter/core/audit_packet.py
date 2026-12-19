"""The text the audit shows you of one run, which is kept as its packet. Pure."""

from collections.abc import Sequence

from lamplighter.core.audit_sample import AuditedRun
from lamplighter.ports import Change

MOST_TEXT_CHARS = 20_000
HASH_CHARS = 12
# Each line of a text after its first starts here, under its heading.
_SET_IN = "\n    "


def packet_text(run: AuditedRun, changes: Sequence[Change]) -> str:
    """Give what you are shown of the run: its message, reply, changes and verdict.

    The first message and the reply are each cut to 20,000 characters.
    Each line of a text is set in under its heading, so no line of a
    reply can pass for a heading of the packet.
    """
    verdict = run.verdict
    message = run.first_message
    lines = [
        f"Run {run.run_id} of session {run.session_id}, ended {run.ended_at}",
        "First message:",
        _set_in(message) if message is not None else "  None: no message started it.",
        "Reply as it was delivered:",
        _set_in(run.reply),
        "Changes:",
        *(_change_line(change) for change in changes),
        *([] if changes else ["  None."]),
        f"Verdict: {verdict.outcome}, by the check {verdict.check_id}"
        f" (hash {verdict.check_hash[:HASH_CHARS]}), {verdict.strength}",
        "Evidence:",
        *(
            f"  {item.kind}: {item.text.replace('\n', _SET_IN)}"
            for item in verdict.evidence
        ),
    ]
    return "\n".join(lines) + "\n"


def _set_in(text: str) -> str:
    cut = len(text) > MOST_TEXT_CHARS
    shown = text[:MOST_TEXT_CHARS].replace("\n", _SET_IN)
    return f"    {shown}" + (
        f"\n    (cut to {MOST_TEXT_CHARS} characters)" if cut else ""
    )


def _change_line(change: Change) -> str:
    if change.happened is None:
        happened = "not known to have happened"
    else:
        happened = "happened" if change.happened else "did not happen"
    error = ", with an error" if change.is_error else ""
    return f"  {change.tool} {change.command or change.target}: {happened}{error}"
