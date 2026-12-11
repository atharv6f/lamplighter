"""Checks the input of an operation store call, so every one refuses the same things."""

from lamplighter.ports.event_check import invalid
from lamplighter.ports.failure import Failure
from lamplighter.ports.json_text import saved_size
from lamplighter.ports.operation_store import OperationEnd
from lamplighter.ports.value_rules import is_time_text


def check_progress(
    done: int | None,
    of: int | None,
    line: str | None,
    max_record_bytes: int,
    source: str,
) -> Failure | None:
    """Give the Failure for progress no operation store may save, or None."""
    if (done is not None and done < 0) or (of is not None and of < 0):
        return invalid("A count of parts must be 0 or more.", source)
    if done is not None and of is not None and done > of:
        return invalid("More parts cannot be done than there are.", source)
    return _sized(line, max_record_bytes, source)


def check_ending(
    ending: OperationEnd, max_record_bytes: int, source: str
) -> Failure | None:
    """Give the Failure for an end no operation store may save, or None."""
    if not is_time_text(ending.at):
        return invalid("An end's time must be in the saved form.", source)
    if (ending.state == "failed") != (ending.failure is not None):
        return invalid("An end carries a failure exactly when it failed.", source)
    if ending.state != "done" and ending.result is not None:
        return invalid("Only work that is done gives a result.", source)
    return _sized(ending, max_record_bytes, source)


def _sized(value: object, max_record_bytes: int, source: str) -> Failure | None:
    try:
        size = saved_size(value)
    except ValueError:
        return invalid("The value cannot be saved as JSON.", source)
    if size > max_record_bytes:
        return Failure(
            kind="too_large",
            effect="none",
            message=f"The value is over {max_record_bytes} bytes.",
            source=source,
        )
    return None
