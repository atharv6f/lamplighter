"""An operation store that scrubs the secrets in use out of what long work saves."""

import dataclasses

from lamplighter.adapters.redacting.forms import Redaction
from lamplighter.ports import (
    Failure,
    OperationEnd,
    OperationRow,
    OperationStore,
    from_plain,
    to_plain,
)

_STORE = "operation store"


class RedactingOperationStore:
    """Scrubs a line, a result and a failure, then saves them.

    Satisfies OperationStore. Long work reads what it likes, so its words
    may hold a secret the way a tool's result can.
    """

    def __init__(self, inner: OperationStore, redaction: Redaction) -> None:
        """Save into `inner`, with the forms of `redaction` taken out."""
        self._inner = inner
        self._redaction = redaction

    async def get(self, operation_id: str) -> OperationRow | None | Failure:
        """Give what `inner` gives."""
        return await self._inner.get(operation_id)

    async def all(self) -> tuple[OperationRow, ...] | Failure:
        """Give what `inner` gives."""
        return await self._inner.all()

    async def progress(
        self, operation_id: str, done: int | None, of: int | None, line: str | None
    ) -> None | Failure:
        """Save the progress in `inner`, its line scrubbed."""
        clean = None if line is None else self._redaction.text(_STORE, line)
        return await self._inner.progress(operation_id, done, of, clean)

    async def end(self, operation_id: str, ending: OperationEnd) -> None | Failure:
        """Save the end in `inner`, its result and its failure's words scrubbed."""
        # The scrub takes an object, so the result goes in one and back out.
        wrapped = self._redaction.json(_STORE, {"result": ending.result})
        if isinstance(wrapped, Failure):
            return wrapped
        failure = ending.failure
        if failure is not None:
            # The whole failure, its detail and its causes included.
            scrubbed = self._redaction.json(_STORE, {"failure": to_plain(failure)})
            if isinstance(scrubbed, Failure):
                return scrubbed
            failure = from_plain(Failure, scrubbed["failure"])
        clean = dataclasses.replace(ending, result=wrapped["result"], failure=failure)
        return await self._inner.end(operation_id, clean)

    async def fail_running(self, at: str) -> int | Failure:
        """Fail the running work in `inner`."""
        return await self._inner.fail_running(at)

    async def drop_ended_before(self, at: str) -> int | Failure:
        """Remove the ended work in `inner`."""
        return await self._inner.drop_ended_before(at)
