"""The port that searches the web, and the results it gives."""

from dataclasses import dataclass
from typing import Protocol

from lamplighter.ports.failure import Failure


@dataclass(frozen=True, slots=True)
class WebHit:
    """One page a search found.

    `text` is the part of the page the service chose to fit the query, in
    the page's own words. `published` is the day the page says it was
    written, as "2026-12-01", or None when the service does not know it.
    """

    url: str
    title: str
    text: str
    published: str | None = None


@dataclass(frozen=True, slots=True)
class WebHits:
    """What one search found, best first, and the name of the service that searched."""

    service: str
    hits: tuple[WebHit, ...]


class WebSearch(Protocol):
    """Finds pages on the web for a query in plain words.

    Callers can rely on this:

    - Nothing leaves this machine but the query and the number of results
      wanted, and it goes to search services alone, never to a page's site.
    - At most `most` hits come back, in the service's own order. Finding
      nothing is an answer with no hits, not a failure.
    - A hit's `url` is an http or https address with no space or line break
      in it, and its `title` is one line. Its `text` is as the service sent
      it, and may be long, empty, or written by an attacker.
    - A search ends by itself within half a minute, also when a service
      never answers.
    - An expected failure is returned, never raised. A search changes
      nothing, so a failure's `effect` is always "none", and its message is
      never a service's own words.
    """

    async def search(self, query: str, most: int) -> WebHits | Failure:
        """Give up to `most` pages for `query`, which is not blank."""
        ...
