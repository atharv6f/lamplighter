"""The search parts of the tests' link, which finds nothing in its stores in memory."""

from collections.abc import Sequence

from lamplighter.app.link.search import SearchParts
from lamplighter.ports import Failure, FoundMissed, FoundName, FoundText
from tests.loop_kit import Loop


class FindsNothing:
    """A search of no saved words. Satisfies SessionSearch and MissedRunSearch."""

    async def names(
        self, words: Sequence[str], limit: int
    ) -> tuple[FoundName, ...] | Failure:
        """Find no name."""
        return ()

    async def texts(
        self, words: Sequence[str], limit: int
    ) -> tuple[FoundText, ...] | Failure:
        """Find no text."""
        return ()

    async def open_texts(
        self, words: Sequence[str], limit: int
    ) -> tuple[FoundText, ...] | Failure:
        """Find no text."""
        return ()

    async def missed(
        self, words: Sequence[str], limit: int
    ) -> tuple[FoundMissed, ...] | Failure:
        """Find no time a job did not run."""
        return ()


def search_parts(loop: Loop) -> SearchParts:
    """Give the search parts of a link whose search finds nothing."""
    del loop
    return SearchParts(sessions=FindsNothing(), missed=FindsNothing())
