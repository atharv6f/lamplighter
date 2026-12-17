"""The port that keeps the rows of long work the owner link starts."""

from dataclasses import dataclass
from typing import Literal, Protocol

from lamplighter.ports.failure import Failure
from lamplighter.ports.json_value import JsonObject, JsonValue

type OperationState = Literal["running", "done", "failed", "cancelled"]
type OperationEndState = Literal["done", "failed", "cancelled"]


@dataclass(frozen=True, slots=True)
class OperationStart:
    """A piece of long work to save as `running`, with the act that starts it.

    `started_by` is the call that started it, `params` its arguments, and
    `session_id` the session it is about, when it is about one, so that the
    session's delete removes the row.
    """

    operation_id: str
    started_by: str
    started_at: str
    params: JsonObject
    session_id: str | None = None


@dataclass(frozen=True, slots=True)
class OperationEnd:
    """How a piece of long work ended.

    `failure` is set exactly when the state is `failed`. `result` is what a
    `done` piece gave; the other states give none.
    """

    state: OperationEndState
    at: str
    result: JsonValue = None
    failure: Failure | None = None


@dataclass(frozen=True, slots=True)
class OperationRow:
    """One piece of long work as it is saved.

    `done` and `of` count its parts, when it counts them, and `line` says
    what it is doing now. `cancel_asked` is set once you asked to cancel it.
    """

    operation_id: str
    started_by: str
    state: OperationState
    started_at: str
    params: JsonObject
    session_id: str | None = None
    ended_at: str | None = None
    done: int | None = None
    of: int | None = None
    line: str | None = None
    failure: Failure | None = None
    result: JsonValue = None
    cancel_asked: bool = False
    v: int = 1


class OperationStore(Protocol):
    """Keeps how each piece of long work stands. Its rows are made by the act store.

    Callers can rely on this:
    - `get` gives one row, or None for an id never saved. `all` gives every
      row, oldest first, then by id.
    - `progress` changes the counts and the line of a `running` row. On a
      row that has ended it is `conflict`, and nothing changes.
    - `end` moves a `running` row to its end state, once. Ending it again
      the same way changes nothing; another way is `conflict`.
    - `fail_running` moves every `running` row to `failed`, with a failure
      of the kind `cancelled`, and gives how many. A new process calls it
      at its start: no work outlives the process that ran it.
    - `drop_ended_before` removes every row that ended before a time, and
      gives how many. A running row stays, however old. A time not in the
      saved form is `invalid_input`.
    - An id never saved is `invalid_input` for `progress` and `end`. A count
      below 0, more parts done than there are, or an end that breaks
      `OperationEnd`'s rule is `invalid_input`; a value over the size limit
      is `too_large`. Nothing is written.
    - An expected failure is returned, never raised.
    """

    async def get(self, operation_id: str) -> OperationRow | None | Failure:
        """Give the row of one piece of work, or None."""
        ...

    async def all(self) -> tuple[OperationRow, ...] | Failure:
        """Give every row, oldest first."""
        ...

    async def progress(
        self, operation_id: str, done: int | None, of: int | None, line: str | None
    ) -> None | Failure:
        """Save how far a running piece of work has come."""
        ...

    async def end(self, operation_id: str, ending: OperationEnd) -> None | Failure:
        """Save how a piece of work ended."""
        ...

    async def fail_running(self, at: str) -> int | Failure:
        """Fail every piece of work still running, as a new process's start does."""
        ...

    async def drop_ended_before(self, at: str) -> int | Failure:
        """Remove the rows of work that ended before `at`; give how many went."""
        ...
