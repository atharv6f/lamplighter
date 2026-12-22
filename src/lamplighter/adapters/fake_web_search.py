"""Search results a test gives, by query. A WebSearch for tests."""

from collections.abc import Mapping, Sequence

from lamplighter.ports import Failure, WebHit, WebHits

SERVICE = "Made-up Search"


class FakeWebSearch:
    """Gives each query the hits the test set. Satisfies WebSearch.

    A query with none set finds nothing. While `failure` is set, every
    search gives it. `asked` lists each query and the number of hits wanted.
    """

    def __init__(self, hits: Mapping[str, Sequence[WebHit]] | None = None) -> None:
        """Hold the hits of each query, best first."""
        self._hits = dict(hits or {})
        self.failure: Failure | None = None
        self.asked: list[tuple[str, int]] = []

    async def search(self, query: str, most: int) -> WebHits | Failure:
        """Note the search, then give the query's hits or the failure."""
        self.asked.append((query, most))
        if self.failure is not None:
            return self.failure
        return WebHits(SERVICE, tuple(self._hits.get(query, ()))[:most])
