"""Each skill's texts over time, read from the configs that were put in use.

The store of configs keeps every config by its id, and the rollout's rows
say when each was put in use and by what. So a skill's earlier texts need
no copies of their own: each is the text some config held while it was
in use, until a later one held another, or none.
"""

import hashlib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from typing import cast

from lamplighter.app.own_files import SKILL_FILE
from lamplighter.app.skill_header import let_out, turned_on
from lamplighter.ports import (
    CandidateBody,
    CandidateRow,
    ConfigStore,
    Failure,
    FromChat,
    JsonObject,
    MoveRow,
    OverrideRow,
    PromotedMove,
    RevertedMove,
    RolloutRow,
)
from lamplighter.ports.owner_records import SkillAuthor


@dataclass(frozen=True, slots=True)
class PutInUse:
    """One config made active: when, which, and the candidate it came from.

    `candidate` is the candidate's own row body, or None for your draft
    and for a going back. `unmeasured` says it was put in use with no
    trial. `from_chat` is the ask in a chat that wrote one of its skills.
    """

    at: str
    config: str
    candidate: CandidateBody | None
    unmeasured: bool
    from_chat: FromChat | None = None


@dataclass(frozen=True, slots=True)
class SkillAsk:
    """What one ask in a chat did to a skill: a line for each time it saved."""

    session: str
    run: str
    said: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class SkillText:
    """One text of a skill: the whole SKILL.md, its mark, and who wrote it.

    `rev` and `text` leave out the mark of a skill you turned off, since the
    switch is no change of its text, and `on` says how the switch stood. `text`
    has the mark of a skill kept on this Mac while it was, and `rev` never does.
    `since` is when a config holding it last went in use after one that
    held another text or none. `unmeasured` and `from_outside` are its
    candidate's, for a text Lamplighter wrote, and false for yours. `ask` is
    the ask in a chat that made the text, or None for a text that came another
    way.
    """

    rev: str
    text: str
    since: str
    author: SkillAuthor
    unmeasured: bool
    from_outside: bool
    on: bool = True
    ask: SkillAsk | None = None


@dataclass(frozen=True, slots=True)
class SkillHistory:
    """A skill's text in use now, or None when it is out of use, and its earlier texts.

    `earlier` holds each other text it had in use once, newest first.
    """

    current: SkillText | None
    earlier: tuple[SkillText, ...]


@dataclass(frozen=True, slots=True)
class _Author:
    author: SkillAuthor
    unmeasured: bool
    from_outside: bool


_YOURS = _Author("you", unmeasured=False, from_outside=False)


def skill_rev(text: str) -> str:
    """Give the mark of a skill's whole SKILL.md: it changes whenever the text does.

    Letting a skill kept on this Mac out to other models is no change of its text.
    """
    return hashlib.sha256(let_out(text).encode("utf-8")).hexdigest()


def skill_texts(record: JsonObject) -> dict[str, str]:
    """Give each skill a stored config holds, by name, as its whole SKILL.md."""
    skills = cast(Mapping[str, Mapping[str, Mapping[str, str]]], record["skills"])
    return {name: files["files"][SKILL_FILE] for name, files in skills.items()}


def puts_in_use(rows: Sequence[RolloutRow]) -> list[PutInUse]:
    """Give each row that made a config active, in order.

    They are the rows the rollout's state counts: an override, a
    promotion and a going back.
    """
    candidates = {
        row.body.candidate: row.body for row in rows if isinstance(row, CandidateRow)
    }
    found: list[PutInUse] = []
    for row in rows:
        if isinstance(row, OverrideRow):
            body = row.body
            made = candidates.get(body.candidate) if body.candidate else None
            found.append(
                PutInUse(row.at, body.config, made, body.unmeasured, body.from_chat)
            )
        elif isinstance(row, MoveRow):
            moved = row.body
            if isinstance(moved, PromotedMove) and moved.candidate is not None:
                made = candidates.get(moved.candidate)
                found.append(PutInUse(row.at, moved.candidate, made, False))
            elif isinstance(moved, RevertedMove):
                found.append(PutInUse(row.at, moved.to, None, False))
    return found


async def read_skill_history(
    configs: ConfigStore, rows: Sequence[RolloutRow]
) -> dict[str, SkillHistory] | Failure:
    """Read every config ever put in use, and give each skill's history.

    A config put in use more than once is read once.
    """
    puts = puts_in_use(rows)
    texts: dict[str, dict[str, str]] = {}
    for put in puts:
        if put.config in texts:
            continue
        record = await configs.get(put.config)
        if isinstance(record, Failure):
            return record
        texts[put.config] = skill_texts(record)
    return skill_history([(put, texts[put.config]) for put in puts])


def skill_history(
    puts: Sequence[tuple[PutInUse, Mapping[str, str]]],
) -> dict[str, SkillHistory]:
    """Give each skill's history from the configs put in use, each with its texts.

    A text keeps the author it had when it first went in use, so a text of
    Lamplighter's that comes back by a going back is still Lamplighter's.

    All that one ask changed is one text of the skill, however often it saved:
    those in between were never what you asked for, so none of them is kept.
    """
    current: dict[str, SkillText] = {}
    earlier: dict[str, dict[str, SkillText]] = {}
    authors: dict[tuple[str, str], _Author] = {}
    asks: dict[tuple[str, str], SkillAsk | None] = {}
    for put, texts in puts:
        for name in [name for name in current if name not in texts]:
            _retire(current, earlier, name)
        for name, held_text in texts.items():
            text = turned_on(held_text)
            on = text == held_text
            rev = skill_rev(text)
            held = current.get(name)
            if held is not None and held.rev == rev:
                current[name] = replace(held, on=on, text=text)
                continue
            ask = asks.setdefault((name, rev), _ask(put, name, held))
            if held is not None and not _same_ask(held.ask, ask):
                _retire(current, earlier, name)
            author = authors.setdefault((name, rev), _author(put, name))
            current[name] = SkillText(
                rev,
                text,
                put.at,
                author.author,
                author.unmeasured,
                author.from_outside,
                on,
                ask,
            )
    names = current.keys() | earlier.keys()
    return {name: _history(current.get(name), earlier.get(name, {})) for name in names}


def _ask(put: PutInUse, name: str, held: SkillText | None) -> SkillAsk | None:
    asked = put.from_chat
    if asked is None or asked.skill != name:
        return None
    before = None if held is None else held.ask
    goes_on = before is not None and before.run == asked.run
    said = (*before.said, asked.said) if before and goes_on else (asked.said,)
    return SkillAsk(asked.session, asked.run, said)


def _same_ask(before: SkillAsk | None, now: SkillAsk | None) -> bool:
    return before is not None and now is not None and before.run == now.run


def _retire(
    current: dict[str, SkillText], earlier: dict[str, dict[str, SkillText]], name: str
) -> None:
    # A text that left use is kept once, with the last time it went in use.
    text = current.pop(name)
    kept = earlier.setdefault(name, {})
    kept.pop(text.rev, None)
    kept[text.rev] = text


def _history(
    current: SkillText | None, earlier: Mapping[str, SkillText]
) -> SkillHistory:
    others = [
        text for rev, text in earlier.items() if current is None or rev != current.rev
    ]
    # Kept in the order each last left use, so the newest is last.
    return SkillHistory(current, tuple(reversed(others)))


def _author(put: PutInUse, name: str) -> _Author:
    # A text is Lamplighter's when the candidate that brought it in was a
    # skill of that name that a model or the agent wrote, or when a chat wrote it
    # at your ask. Then its header says whether it was after outside text.
    if put.from_chat is not None and put.from_chat.skill == name:
        return _Author("lamplighter", unmeasured=False, from_outside=False)
    made = put.candidate
    if made is None or made.surface != "skill" or made.target != name:
        return _YOURS
    if made.proposer.kind == "you":
        return _YOURS
    return _Author(
        "lamplighter",
        unmeasured=put.unmeasured or made.unmeasured,
        from_outside=made.from_outside,
    )
