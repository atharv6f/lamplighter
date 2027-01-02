"""The read `search.find`: the saved things some words are in.

It looks in chats, artifacts, facts, jobs and skills, each in its own store,
and gives each thing once. No index is kept for it but the artifacts' own, so
what is deleted is never found. Nothing about a search is saved.
"""

from dataclasses import dataclass

from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.search_kinds import (
    Words,
    found_artifacts,
    found_chats,
    found_facts,
    found_jobs,
    found_skills,
)
from lamplighter.core.link.search_words import words_of
from lamplighter.ports import (
    LONGEST_SEARCH,
    ArtifactLibrary,
    Asker,
    ConfigStore,
    DeletedStore,
    Failure,
    JobStore,
    LinkStore,
    MemoryStore,
    RolloutLedger,
    SessionSearch,
    may_know,
)
from lamplighter.ports.owner_link import PAGE, Refusal, refusal
from lamplighter.ports.owner_records import (
    SearchFindParams,
    SearchFindReturns,
    SearchHit,
)

# How many of each kind are given when the call says nothing.
OF_EACH_KIND = 20
# Only your own devices reach the owner link.
_ASKER: Asker = "you"


@dataclass(frozen=True)
class SearchParts:
    """The stores a search reads. `links` and `deleted` say where a thing is from.

    `configs` and `rollout` hold the skills in use.
    """

    sessions: SessionSearch
    artifacts: ArtifactLibrary
    links: LinkStore
    deleted: DeletedStore
    memory: MemoryStore
    jobs: JobStore
    configs: ConfigStore
    rollout: RolloutLedger


async def search_find(
    context: LinkContext, params: SearchFindParams
) -> SearchFindReturns | Refusal | Failure:
    """Give what the words are in, at most `limit` of each kind."""
    folded = words_of(params.words)
    if not folded:
        return refusal("bad_request", "Give at least one word to look for.")
    if len(params.words) > LONGEST_SEARCH:
        return refusal("bad_request", f"Give at most {LONGEST_SEARCH} characters.")
    limit = OF_EACH_KIND if params.limit is None else params.limit
    if not 1 <= limit <= PAGE:
        return refusal("bad_request", f"The limit is from 1 to {PAGE}.")
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    parts = context.own.get(SearchParts)
    hits = await _every_kind(parts, Words(params.words, folded), limit)
    if isinstance(hits, Failure):
        return hits
    return SearchFindReturns(hits=hits, at_pos=at_pos)


async def _every_kind(
    parts: SearchParts, words: Words, limit: int
) -> tuple[SearchHit, ...] | Failure:
    # Every hit passes the one rule on who may know of it here, whichever
    # store it is from.
    hits: list[SearchHit] = []
    # Each search starts when the one before it is done, so one that fails
    # leaves none behind it half started.
    for find in (
        lambda: found_chats(parts.sessions, words, limit),
        lambda: found_artifacts(
            parts.artifacts, parts.links, parts.deleted, words, limit
        ),
        lambda: found_facts(parts.memory, parts.deleted, words, limit),
        lambda: found_jobs(parts.jobs, parts.sessions, words, limit),
        lambda: found_skills(parts.configs, parts.rollout, words, limit),
    ):
        found = await find()
        if isinstance(found, Failure):
            return found
        hits.extend(hit for hit in found if may_know(_ASKER, hit.kept_here))
    return tuple(hits)


READS = {"search.find": search_find}
