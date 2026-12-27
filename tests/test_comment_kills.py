"""A comment is worked on once and never lost, wherever the service is killed."""

import asyncio
import random
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from itertools import count
from pathlib import Path

import pytest

from lamplighter.ports import (
    ArtifactChange,
    ArtifactComment,
    ArtifactComments,
    ArtifactStore,
    Asker,
    ChangedBy,
    Failure,
    NewArtifact,
    NewComment,
    NewCommentLine,
    SavedVersion,
    WritePart,
)
from tests.artifact_kit import ARTIFACT, change, ids, text
from tests.comment_kit import Desk, Does, desk, part_shown
from tests.port_counter import CountedInbox, CountedLog, Counter, When

ONE, TWO = ids(1, 2)
# More than the calls of any one scenario below.
MOST_CALLS = 400


class Killed(BaseException):
    """The service dies here. Nothing in the code may catch it."""


@dataclass
class CountedStore:
    """Counts the saves of a desk. Satisfies ArtifactStore."""

    inner: ArtifactStore
    counter: Counter

    async def make(self, new: NewArtifact) -> SavedVersion | Failure:
        return await self.inner.make(new)

    async def save(self, change: ArtifactChange) -> SavedVersion | Failure:
        return await self.counter.around("save", lambda: self.inner.save(change))

    async def delete(
        self, artifact_id: str, by: ChangedBy, asker: Asker
    ) -> None | Failure:
        raise AssertionError("a desk deletes nothing")

    async def bring_back(
        self, artifact_id: str, by: ChangedBy, asker: Asker
    ) -> None | Failure:
        raise AssertionError("a desk brings nothing back")

    async def empty(self, artifact_id: str, by: ChangedBy) -> None | Failure:
        raise AssertionError("a desk empties nothing")


@dataclass
class CountedComments:
    """Counts what a desk asks of the comments. Satisfies ArtifactComments."""

    inner: ArtifactComments
    counter: Counter

    async def add(self, comment: NewComment) -> None | Failure:
        return await self.inner.add(comment)

    async def add_line(
        self, line: NewCommentLine, by: ChangedBy, asker: Asker, outside: bool
    ) -> None | Failure:
        return await self.counter.around(
            "add_line", lambda: self.inner.add_line(line, by, asker, outside)
        )

    async def get(self, comment_id: str) -> ArtifactComment | None | Failure:
        return await self.inner.get(comment_id)

    async def on(self, artifact_id: str) -> tuple[ArtifactComment, ...] | Failure:
        return await self.inner.on(artifact_id)

    async def waiting(self) -> tuple[ArtifactComment, ...] | Failure:
        return await self.inner.waiting()

    async def mark(self) -> str | Failure:
        return await self.inner.mark()

    async def in_chat(self, session_id: str) -> tuple[ArtifactComment, ...] | Failure:
        return await self.inner.in_chat(session_id)


@dataclass
class Killing:
    """Kills at the calls in `at`, counted over all the desks of a test."""

    at: set[tuple[int, When]]
    counter: Counter = field(default_factory=Counter)
    kills: int = 0

    def __post_init__(self) -> None:
        self.counter.hook = self._hook

    async def _hook(self, number: int, when: When, name: str) -> None:
        del name
        if (number, when) in self.at:
            self.kills += 1
            raise Killed

    def around(self, kit: Desk) -> None:
        """Put the counting in front of everything a desk writes."""
        kit.loop.log = CountedLog(kit.loop.log, self.counter)
        kit.loop.inbox = CountedInbox(kit.loop.inbox, self.counter)
        kit.world.store = CountedStore(kit.world.store, self.counter)
        kit.world.comments = CountedComments(kit.world.comments, self.counter)


def louder(message: str) -> str:
    return f"{part_shown(message)}!"


DOES = {
    "Louder": Does("It's louder now.", louder),
    "Why?": Does("Because of the rain."),
}


async def until_answered(kit: Desk) -> None:
    """Start the desk again after each kill, until every comment has an answer."""
    while True:
        try:
            await kit.until_answered()
        except Killed:
            continue
        return


async def two_on_one_part_and_a_question(kit: Desk) -> None:
    """Check that two changes are each made once and a question is answered once."""
    comments = [
        await kit.add(1, "Louder", ONE),
        await kit.add(2, "Louder", ONE),
        await kit.add(3, "Why?", TWO),
    ]
    await until_answered(kit)
    assert await kit.texts() == ["Bring bread!!", "Bring cheese"]
    for comment_id in comments:
        lines = (await kit.comment(comment_id)).lines
        assert [line.state for line in lines] == ["waiting", "done"]
    versions = await kit.world.library.versions(ARTIFACT)
    assert not isinstance(versions, Failure)
    assert len(versions) == 3


@pytest.mark.parametrize("when", ["before", "after"])
def test_a_kill_at_any_call_loses_nothing_and_repeats_nothing(
    tmp_path: Path, when: When
) -> None:
    parts = (text(1, "Bring bread"), text(2, "Bring cheese"))
    for number in range(1, MOST_CALLS):
        folder = tmp_path / str(number)
        folder.mkdir()
        kit = desk(folder, parts, DOES)
        killing = Killing({(number, when)})
        killing.around(kit)
        asyncio.run(two_on_one_part_and_a_question(kit))
        kit.world.connection.close()
        if not killing.kills:
            assert number > 40, "the sweep reached the calls of the desk"
            return
    raise AssertionError("the scenario makes more calls than the sweep tries")


@pytest.mark.parametrize("seed", range(40))
def test_drawn_comments_typing_and_kills(tmp_path: Path, seed: int) -> None:
    drawn = random.Random(seed)
    parts = tuple(text(n, f"Part {n}") for n in range(1, 5))
    kit = desk(tmp_path, parts, DOES, seconds=drawn.choice([0.0, 1.0, 5.0]))
    kills: set[tuple[int, When]] = {
        (drawn.randrange(1, 500), drawn.choice(("before", "after"))) for _ in range(12)
    }
    killing = Killing(kills)
    killing.around(kit)
    asked: dict[str, tuple[str, str]] = {}
    typed: list[tuple[str, str]] = []

    async def write_or_type(number: int) -> None:
        part_id = drawn.choice(ids(1, 2, 3, 4))
        if drawn.random() < 0.7:
            words = drawn.choice(("Louder", "Louder", "Why?"))
            asked[await kit.add(number, words, part_id)] = (words, part_id)
            return
        at = await kit.world.library.get(ARTIFACT)
        assert at is not None and not isinstance(at, Failure)
        now = next(p for p in at.parts if p.part_id == part_id).body["md"]
        mark = f"<{number}>"
        new = f"{now} {mark}"
        edit = WritePart(part_id, at.version, {"md": new}, new)
        saved = await kit.world.store.save(change(edit, change_id=mark))
        assert not isinstance(saved, Failure)
        typed.append((part_id, mark))

    async def scenario() -> None:
        for number in range(1, 13):
            try:
                await write_or_type(number)
            except Killed:
                # The app asks again, and what was saved before the kill stays.
                continue
            moment = drawn.randrange(60)

            try:
                await kit.until(after_turns(moment))
            except Killed:
                continue
        await until_answered(kit)

    asyncio.run(scenario())
    asyncio.run(_all_there(kit, asked, typed))


def after_turns(turns: int) -> Callable[[], Awaitable[bool]]:
    """Say yes once asked that many times, which stops a desk part way."""
    asked = count(1)

    async def passed() -> bool:
        return next(asked) > turns

    return passed


async def _all_there(
    kit: Desk, asked: dict[str, tuple[str, str]], typed: list[tuple[str, str]]
) -> None:
    at = await kit.world.library.get(ARTIFACT)
    assert at is not None and not isinstance(at, Failure)
    now = {part.part_id: str(part.body["md"]) for part in at.parts}
    for part_id, mark in typed:
        assert now[part_id].count(mark) == 1
    for part_id, words in now.items():
        done = 0
        for comment_id, (said, on) in asked.items():
            lines = (await kit.comment(comment_id)).lines
            assert len(lines) == 2
            done += on == part_id and said == "Louder" and lines[-1].state == "done"
        assert words.count("!") == done
