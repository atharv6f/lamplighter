"""How a command the workspace ran ended, as the failure it gives when not with 0."""

from lamplighter.ports import ExecResult, Failure

# The most lines of a command's output a failure carries.
_LAST_LINES = 20
_SOURCE = "GitWorkspace"


def ended(ran: ExecResult | Failure, what: str) -> Failure | None:
    """Give `unavailable` with the last lines, for a command that did not end with 0."""
    if isinstance(ran, Failure):
        return ran
    if ran.exit_code == 0:
        return None
    lines = ran.output.decode("utf-8", "replace").splitlines()[-_LAST_LINES:]
    return Failure(
        kind="unavailable",
        effect="none",
        message=f"{what} {_how(ran)}.",
        source=_SOURCE,
        detail={"output": "\n".join(lines)},
    )


def _how(ran: ExecResult) -> str:
    if ran.timed_out:
        return "ran out of time"
    if ran.cancelled:
        return "was cancelled"
    if ran.exit_code is None:
        # Killed when its output passed the cap, or by a signal from outside.
        return f"was ended by signal {ran.signal}"
    return f"ended with {ran.exit_code}"
