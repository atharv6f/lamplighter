"""The pages the service waits for the app to lay out, and their answers.

Only the app draws a page, and the app only ever asks the service. So a
page to lay out waits here, the app is told that the list changed, reads
it, and answers. The list lives only in the running service: a wait ends
with its caller, and a kill ends every one.
"""

import asyncio
from collections.abc import Callable
from dataclasses import dataclass

from lamplighter.ports import Failure, FailureKind, IdSource

# A deck takes the app well under a second. This leaves room for a Mac that
# is busy with a model.
WAIT_S = 15.0


@dataclass(frozen=True)
class WantedLayout:
    """One page that waits: the wait's id, the artifact, its version and its tab."""

    layout_id: str
    artifact_id: str
    version: int
    tab: str | None


class PageLayouts:
    """The pages that wait now.

    It is made before the service opens its link, so until `connect` is
    called nothing is there that could lay a page out.
    """

    def __init__(self, ids: IdSource, wait_s: float = WAIT_S) -> None:
        """Start with no page waiting. A wait's id comes from `ids`."""
        self._ids = ids
        self._wait_s = wait_s
        self._waits: dict[WantedLayout, asyncio.Future[str | None]] = {}
        self._watched: Callable[[], bool] = lambda: False
        self._changed: Callable[[], None] = lambda: None

    def connect(self, watched: Callable[[], bool], changed: Callable[[], None]) -> None:
        """Ask `watched` if a client listens, and call `changed` when the list moves."""
        self._watched, self._changed = watched, changed

    async def measured(
        self, artifact_id: str, version: int, tab: str | None
    ) -> str | Failure:
        """Wait for what the app measured on a page, as the JSON it sends."""
        if not self._watched():
            return _failure("unavailable", "The app is not open, and only it can look.")
        wanted = WantedLayout(self._ids.new_id(), artifact_id, version, tab)
        answer: asyncio.Future[str | None] = asyncio.get_running_loop().create_future()
        self._waits[wanted] = answer
        self._changed()
        try:
            async with asyncio.timeout(self._wait_s):
                found = await answer
        except TimeoutError:
            return _failure("timeout", "The app did not lay the page out in time.")
        finally:
            del self._waits[wanted]
            self._changed()
        if found is None:
            return _failure("unavailable", "The app could not lay the page out.")
        return found

    def wanted(self) -> tuple[WantedLayout, ...]:
        """Give the pages that wait now, the longest wait first."""
        return tuple(self._waits)

    def answer(self, layout_id: str, found: str | None) -> None:
        """Give a page's wait its answer. One that no longer waits is let go."""
        for wanted, answer in self._waits.items():
            if wanted.layout_id == layout_id and not answer.done():
                answer.set_result(found)


def _failure(kind: FailureKind, message: str) -> Failure:
    return Failure(kind=kind, effect="none", message=message, source="page_layouts")
