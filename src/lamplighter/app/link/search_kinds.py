"""How a search looks in each kind of saved thing.

Each function gives at most `limit` hits of its kind: those found by name
first, then the newest first. Every word must be in one name or one text.
Each hit says whether its thing is kept here and who wrote its words, as the
store has it: the caller decides who may see it.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from lamplighter.app.link.skills import skill_in_use
from lamplighter.app.readers.gone import gone
from lamplighter.app.skill_header import SkillFile, read_skill_file
from lamplighter.app.skill_history import SkillText, read_skill_history
from lamplighter.core.link.marked_text import marked
from lamplighter.core.link.search_words import line_around
from lamplighter.ports import (
    KEPT_STATUSES,
    ArtifactHead,
    ArtifactLibrary,
    ConfigStore,
    DeletedStore,
    Failure,
    FoundInRun,
    FoundText,
    JobStore,
    LinkStore,
    MemoryItem,
    MemoryStore,
    RolloutLedger,
    SavedJob,
    SessionSearch,
    ThingName,
)
from lamplighter.ports.owner_records import MarkedText, SearchHit, TextSource


@dataclass(frozen=True, slots=True)
class Words:
    """The words of a search: as typed, and each folded to one case."""

    typed: str
    folded: tuple[str, ...]

    def all_in(self, text: str) -> bool:
        """Say whether the text holds every word, whatever its case."""
        folded = text.casefold()
        return all(word in folded for word in self.folded)

    def line_of(self, text: str, source: TextSource) -> MarkedText:
        """Give the part of the text around the first word."""
        return line_around(text, self.folded[0], source)


type _Hits = Sequence[SearchHit] | Failure


async def found_chats(sessions: SessionSearch, words: Words, limit: int) -> _Hits:
    """Look in the chats' names, their messages and their replies."""
    named = await sessions.names(words.folded, limit)
    if isinstance(named, Failure):
        return named
    texts = await sessions.chats(words.folded, limit)
    if isinstance(texts, Failure):
        return texts
    hits = [
        SearchHit(what="chat", id=each.session_id, at=each.at, kept_here=each.kept_here)
        for each in named
    ]
    by_name = {each.session_id for each in named}
    hits.extend(
        _chat_hit(each, words) for each in texts if each.session_id not in by_name
    )
    return hits[:limit]


def _chat_hit(found: FoundText, words: Words) -> SearchHit:
    return SearchHit(
        what="chat",
        id=found.session_id,
        line=words.line_of(found.text, found.source),
        at=found.at,
        kept_here=found.kept_here,
        item=found.event_id,
        replaced=True if found.replaced else None,
    )


async def found_artifacts(
    library: ArtifactLibrary,
    links: LinkStore,
    deleted: DeletedStore,
    words: Words,
    limit: int,
) -> _Hits:
    """Look in the artifacts' titles and parts, by the artifacts' own index."""
    # The kept ones are asked for here and judged with every other hit.
    found = await library.find(words.typed, limit, kept_here=True)
    if isinstance(found, Failure):
        return found
    hits: list[SearchHit] = []
    for each in found:
        chat = await _made_in(each.head, links, deleted)
        if isinstance(chat, Failure):
            return chat
        source: TextSource = "outside" if each.head.outside else "model"
        in_part = each.part_id is not None
        hits.append(
            SearchHit(
                what="artifact",
                id=each.head.artifact_id,
                name=marked(each.head.title, source),
                line=marked(each.line, source) if in_part else None,
                at=each.head.changed_at,
                kept_here=each.head.kept_here,
                session=chat,
                artifact_type=each.head.type,
            )
        )
    return hits


async def _made_in(
    artifact: ArtifactHead, links: LinkStore, deleted: DeletedStore
) -> str | None | Failure:
    # An artifact outlives the chat it was made in, and so does its link.
    found = await links.linked_from(ThingName("artifact", artifact.artifact_id))
    if isinstance(found, Failure):
        return found
    chat = next((link.target for link in found if link.how == "made_in"), None)
    return None if chat is None else await _while_kept(chat.id, deleted)


async def _while_kept(session_id: str, deleted: DeletedStore) -> str | None | Failure:
    left = await gone(deleted, ThingName("chat", session_id))
    if isinstance(left, Failure):
        return left
    return session_id if left is None else None


async def found_facts(
    memory: MemoryStore, deleted: DeletedStore, words: Words, limit: int
) -> _Hits:
    """Look in the facts that are kept, those held for your yes among them."""
    stored = await memory.items()
    if isinstance(stored, Failure):
        return stored
    found = [
        item
        for item in stored.items
        if item.status in KEPT_STATUSES and words.all_in(item.text)
    ]
    found.sort(key=lambda item: item.changed_at, reverse=True)
    hits: list[SearchHit] = []
    for item in found[:limit]:
        chat = item.session_id and await _while_kept(item.session_id, deleted)
        if isinstance(chat, Failure):
            return chat
        hits.append(_fact_hit(item, chat or None, words))
    return hits


def _fact_hit(item: MemoryItem, chat: str | None, words: Words) -> SearchHit:
    source: TextSource = "you" if item.source == "you" else "model"
    return SearchHit(
        what="fact",
        id=item.id,
        line=words.line_of(item.text, "outside" if item.tainted else source),
        at=item.changed_at,
        kept_here=item.kept_here,
        session=chat,
    )


async def found_jobs(
    jobs: JobStore, sessions: SessionSearch, words: Words, limit: int
) -> _Hits:
    """Look in what each job is and where it stands, then in its runs.

    A check has no page to open. It is found by its chat, where all it said is.
    """
    saved = await jobs.all()
    if isinstance(saved, Failure):
        return saved
    runs = await sessions.runs(words.folded, limit)
    if isinstance(runs, Failure):
        return runs
    in_runs = {each.job_id: each for each in runs}
    hits: list[SearchHit] = []
    for each in saved:
        if each.job.watch is not None:
            continue
        hit = _job_hit(each, words) or _run_hit(each, in_runs.get(each.job.id), words)
        if hit is not None:
            hits.append(hit)
    hits.sort(key=lambda hit: hit.at, reverse=True)
    # The sort keeps the order of what is equal, so each half stays newest first.
    hits.sort(key=lambda hit: hit.line is not None)
    return hits[:limit]


def _job_name(saved: SavedJob) -> MarkedText:
    return marked(saved.job.name, "outside" if saved.job.outside else "you")


def _job_hit(saved: SavedJob, words: Words) -> SearchHit | None:
    # The job as you set it up, and then where one of its runs left it, whose
    # words have that run's own marks.
    job, standing = saved.job, saved.standing
    source: TextSource = "outside" if job.outside else "you"
    if words.all_in(job.name):
        return _hit_of(saved, None, job.kept_here)
    for told in job.told:
        if words.all_in(told.text):
            return _hit_of(saved, words.line_of(told.text, source), job.kept_here)
    if standing is None:
        return None
    wrote: TextSource = "outside" if standing.outside else "model"
    kept_here = job.kept_here or standing.kept_here
    for text in (standing.headline, standing.line, *(x.text for x in standing.next)):
        if words.all_in(text):
            return _hit_of(saved, words.line_of(text, wrote), kept_here)
    return None


def _hit_of(saved: SavedJob, line: MarkedText | None, kept_here: bool) -> SearchHit:
    return SearchHit(
        what="job",
        id=saved.job.id,
        name=_job_name(saved),
        line=line,
        at=saved.made_at,
        kept_here=kept_here,
    )


def _run_hit(
    saved: SavedJob, found: FoundInRun | None, words: Words
) -> SearchHit | None:
    if found is None:
        return None
    text = found.text
    return SearchHit(
        what="job",
        id=saved.job.id,
        name=_job_name(saved),
        line=words.line_of(text.text, text.source),
        at=text.at,
        kept_here=saved.job.kept_here or text.kept_here,
        session=text.session_id,
        item=text.event_id,
    )


async def found_skills(
    configs: ConfigStore, rollout: RolloutLedger, words: Words, limit: int
) -> _Hits:
    """Look in the skills in use: their names, then their descriptions and texts."""
    rows = await rollout.rows()
    if isinstance(rows, Failure):
        return rows
    history = await read_skill_history(configs, rows)
    if isinstance(history, Failure):
        return history
    hits = [
        hit
        for name, held in history.items()
        if held.current is not None
        and (hit := _skill_hit(name, held.current, words)) is not None
    ]
    hits.sort(key=lambda hit: hit.at, reverse=True)
    hits.sort(key=lambda hit: hit.line is not None)
    return hits[:limit]


def _skill_hit(name: str, held: SkillText, words: Words) -> SearchHit | None:
    # A skill is never kept here.
    skill = skill_in_use(name, held)
    source: TextSource = "outside" if skill.read_outside else skill.description.source
    file = read_skill_file(held.text)
    in_name = words.all_in(name)
    texts = [skill.description.text]
    if isinstance(file, SkillFile):
        texts.append(file.body)
    found = next((text for text in texts if words.all_in(text)), None)
    if not in_name and found is None:
        return None
    line = None if in_name or found is None else words.line_of(found, source)
    return SearchHit(what="skill", id=name, line=line, at=held.since, kept_here=False)
