"""A web search that asks one service, and the next when that one cannot answer."""

from lamplighter.ports import Failure, WebHits, WebSearch


class SearchInTurn:
    """Asks each search in order until one answers. Satisfies WebSearch.

    A free service refuses past its limit, and any service can be down, so
    one alone would leave the agent with no search. An answer with no hits
    is an answer: the next service is not asked for more. The searches
    together must keep the port's time.
    """

    def __init__(self, first: WebSearch, *others: WebSearch) -> None:
        """Ask `first`, then the others, in this order."""
        self._searches = (first, *others)

    async def search(self, query: str, most: int) -> WebHits | Failure:
        """Give the first answer, or one failure that names each service's reason."""
        failures: list[Failure] = []
        for search in self._searches:
            got = await search.search(query, most)
            if not isinstance(got, Failure):
                return got
            failures.append(got)
        return Failure(
            kind="unavailable",
            effect="none",
            message=" ".join(failure.message for failure in failures),
            source="WebSearch/in_turn",
            cause=failures[-1],
        )
