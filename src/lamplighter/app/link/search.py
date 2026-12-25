"""The read `search.find`: words found in your saved sessions.

A hit in a session's name, or in the name of a job whose time did not
run, comes before a hit in a message or a reply, and each kind comes
newest first. A word matches whatever its case, and a
hit holds every word. Nothing about a search is saved. No index is kept:
each search reads the log once, so a deleted session is never found.
"""

from dataclasses import dataclass

from lamplighter.app.link.context import LinkContext
from lamplighter.core.link.missed_line import missed_line
from lamplighter.core.link.search_words import line_around, words_of
from lamplighter.ports import (
    Failure,
    FoundMissed,
    FoundName,
    FoundText,
    MissedRunSearch,
    SessionSearch,
)
from lamplighter.ports.owner_link import PAGE, Refusal, refusal
from lamplighter.ports.owner_records import (
    SearchFindParams,
    SearchFindReturns,
    SearchHit,
)


@dataclass(frozen=True)
class SearchParts:
    """What a search reads: the saved sessions, and the job ledger's times."""

    sessions: SessionSearch
    missed: MissedRunSearch


async def search_find(
    context: LinkContext, params: SearchFindParams
) -> SearchFindReturns | Refusal | Failure:
    """Give at most `limit` hits, names first, each kind newest first."""
    words = words_of(params.words)
    if not words:
        return refusal("bad_request", "Give at least one word to look for.")
    limit = PAGE if params.limit is None else params.limit
    if not 1 <= limit <= PAGE:
        return refusal("bad_request", f"The limit is from 1 to {PAGE}.")
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    parts = context.own.get(SearchParts)
    names = await _in_names(parts, words, limit)
    if isinstance(names, Failure):
        return names
    texts = (
        await parts.sessions.texts(words, limit - len(names))
        if len(names) < limit
        else ()
    )
    if isinstance(texts, Failure):
        return texts
    hits = (*names, *(_text_hit(found, words[0]) for found in texts))
    return SearchFindReturns(hits=hits, at_pos=at_pos)


async def _in_names(
    parts: SearchParts, words: tuple[str, ...], limit: int
) -> list[SearchHit] | Failure:
    # The hits in a name: sessions' and the missed times' jobs', joined
    # newest first. Each list is newest first, so its first `limit` hold
    # every hit the joined list keeps.
    sessions = await parts.sessions.names(words, limit)
    if isinstance(sessions, Failure):
        return sessions
    missed = await parts.missed.missed(words, limit)
    if isinstance(missed, Failure):
        return missed
    hits = [
        *(_name_hit(found, words[0]) for found in sessions),
        *(_missed_hit(found) for found in missed),
    ]
    hits.sort(key=lambda hit: hit.at or "", reverse=True)
    return hits[:limit]


def _name_hit(found: FoundName, word: str) -> SearchHit:
    return SearchHit(
        what="session",
        id=found.session_id,
        line=line_around(found.name, word, "you"),
        at=found.at,
        private=found.private,
    )


def _missed_hit(found: FoundMissed) -> SearchHit:
    return SearchHit(
        what="occurrence",
        id=found.key,
        line=missed_line(found.job_id, found.reason),
        at=found.due_at,
        private=found.private,
    )


def _text_hit(found: FoundText, word: str) -> SearchHit:
    return SearchHit(
        what="session",
        id=found.session_id,
        item=found.event_id,
        line=line_around(found.text, word, found.source),
        at=found.at,
        private=found.private,
        replaced=True if found.replaced else None,
    )


READS = {"search.find": search_find}
