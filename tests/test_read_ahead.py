"""The reading of a new chat's instructions when the service starts."""

import asyncio
import dataclasses
from collections.abc import AsyncGenerator, Awaitable, Callable
from pathlib import Path

import pytest

from lamplighter.adapters.memory_files import FileMemoryStore
from lamplighter.app import read_ahead
from lamplighter.app.config import Config
from lamplighter.app.model_set import ModelSet
from lamplighter.app.own_context import NOTHING_OF_YOURS, OwnContext
from lamplighter.app.own_files import read_own_folder
from lamplighter.app.owner import Owner, write_owner
from lamplighter.app.read_ahead import AGAIN_AFTER_S, LOOK_EVERY_S, NewChat, ReadAhead
from lamplighter.app.service import ServiceParts, run_service
from lamplighter.ports import (
    ErrorEvent,
    Failure,
    ModelEvent,
    ModelProfile,
    ModelRequest,
    TextEvent,
    utc_text,
)
from scripts.made_up_jobs import write_jobs
from tests import service_kit
from tests.fake_bot_api import OWNER_ID
from tests.ladder_kit import SteeredHealth
from tests.memory_kit import YOU, by_command
from tests.model_by_request import ModelByRequest, model_set
from tests.model_samples import PROFILE
from tests.service_kit import (
    ZONE,
    Served,
    answers,
    deps_given,
    ended,
    sent_starting,
    served,
    stop_politely,
    until,
    until_in_time,
)
from tests.test_service_jobs import JOBS
from tests.waiting_clock import WaitingClock

HERE = dataclasses.replace(PROFILE, stays_on_mac=True)
NO_ANSWER = Failure("unavailable", "none", "made-up server is down", "test")
SKILL = (
    '---\nname: letters\ndescription: "How to write a made-up letter."\n---\nShort.\n'
)


ANY_CALL = ModelRequest(
    system=(),
    messages=(),
    tools=(),
    max_output=10,
    cache_hints=(),
    deadline_ms=1_000,
    retries=0,
)


def is_reading(request: ModelRequest) -> bool:
    """Say whether the request asks for no more than one token, as a reading does."""
    return request.max_output == 1


class Model(ModelByRequest):
    """A made-up model that notes when each call begins and ends.

    A reading goes on until the test sets `read`, and then fails while
    `failing` counts down. With `breaks_off` it reads, and its one word makes no
    whole reply.
    """

    def __init__(self, profile: ModelProfile) -> None:
        super().__init__(answers, profile=profile)
        self.noted: list[str] = []
        self.read = asyncio.Event()
        self.failing = 0
        self.breaks_off = False

    async def stream(self, request: ModelRequest) -> AsyncGenerator[ModelEvent]:
        kind = "reading" if is_reading(request) else "call"
        self.noted.append(f"{kind} begins")
        try:
            if kind == "reading":
                await self.read.wait()
                if self.failing:
                    self.failing -= 1
                    yield ErrorEvent(NO_ANSWER, None, 0)
                    return
                if self.breaks_off:
                    yield TextEvent(index=0, text="<tool_call>")
                    yield ErrorEvent(NO_ANSWER, None, 0)
                    return
            async for event in super().stream(request):
                yield event
        finally:
            self.noted.append(f"{kind} ends")


@dataclasses.dataclass
class Scene:
    """One service with the made-up model in the place of each of its models."""

    made: Served
    parts: ServiceParts
    model: Model


def own_things(folder: Path) -> OwnContext:
    """Give a made-up person's own rules and one skill, as read from their folder."""
    (folder / "skills" / "letters").mkdir(parents=True)
    (folder / "skills" / "letters" / "SKILL.md").write_text(SKILL)
    (folder / "AGENTS.md").write_text("Made-up rule: answer in one line.\n")
    read = read_own_folder(folder, 4_000, 3)
    return dataclasses.replace(
        NOTHING_OF_YOURS, instructions=read.instructions, skills=read.skills
    )


def with_own_things(monkeypatch: pytest.MonkeyPatch, own: OwnContext) -> None:
    """Have the next service made start on settings with these things of yours."""
    plain = service_kit.service_config

    def config(folder: Path) -> Config:
        return dataclasses.replace(plain(folder), own=own)

    monkeypatch.setattr(service_kit, "service_config", config)


def scene_on(
    folder: Path, monkeypatch: pytest.MonkeyPatch, profile: ModelProfile
) -> Scene:
    monkeypatch.setattr(service_kit, "PROFILE", profile)
    made, model = served(folder), Model(profile)

    def models(config: Config) -> ModelSet:
        # A job kept here starts only once its model says it is up.
        up = {entry.name: SteeredHealth() for entry in config.models}
        return dataclasses.replace(model_set(config, model), health=up)

    parts = dataclasses.replace(made.parts, models=models)
    return Scene(made, parts, model)


def play(scene: Scene, act: Callable[[], Awaitable[None]]) -> None:
    """Run the service until `act` is over, then stop it as launchd does."""

    async def whole() -> int:
        running = asyncio.ensure_future(run_service(scene.made.config, scene.parts))
        await act()
        stop_politely()
        return await ended(running)

    assert asyncio.run(whole()) == 0


def test_what_is_read_is_the_start_of_the_next_new_chat(
    short_tmp: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Your own rules, a skill and a saved fact are all in the texts of a chat.
    with_own_things(monkeypatch, own_things(short_tmp / "own"))
    scene = scene_on(short_tmp, monkeypatch, HERE)
    memory = FileMemoryStore(scene.made.folder / "memory")
    fact = by_command("m-000000000001", "Sam lives in a made-up town.")
    # A fact only a chat that is kept on this Mac is told.
    kept = by_command("m-000000000002", "Sam plans a made-up party.", kept_here=True)
    for each in (fact, kept):
        assert asyncio.run(memory.put(each, YOU)) is None
    scene.model.read.set()

    async def act() -> None:
        await until(lambda: "reading ends" in scene.model.noted, "read ahead")
        scene.made.api.message("Hello.")
        await until(lambda: len(scene.model.requests) > 1, "answer")
        # Time goes on, and nothing is read a second time.
        await scene.made.clock.advance(3 * AGAIN_AFTER_S)

    play(scene, act)
    reading, chat = scene.model.requests[:2]
    assert is_reading(reading) and not is_reading(chat)
    assert reading.system == chat.system
    assert reading.tools == chat.tools
    assert reading.effort == chat.effort
    told = "\n".join(chat.system)
    for words in ("Made-up rule", "a made-up letter", "made-up town", "made-up party"):
        assert words in told
    assert sum(map(is_reading, scene.model.requests)) == 1


def test_a_paid_model_is_sent_nothing(
    short_tmp: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    scene = scene_on(short_tmp, monkeypatch, PROFILE)

    async def act() -> None:
        await until_in_time(
            lambda: scene.made.clock.seconds > 3 * AGAIN_AFTER_S,
            scene.made.clock,
            "let time go on",
        )

    play(scene, act)
    assert scene.model.noted == []


def test_a_new_chat_waits_for_the_reading_of_its_own_start(
    short_tmp: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    scene = scene_on(short_tmp, monkeypatch, HERE)
    made, noted = scene.made, scene.model.noted

    async def act() -> None:
        await until(lambda: noted == ["reading begins"], "read ahead")
        made.api.message("Hello.")
        # The chat's turn has begun, and its call is held back.
        await until_in_time(lambda: bool(given), made.clock, "start the chat")
        await made.clock.advance(1.0)
        assert noted == ["reading begins"]
        scene.model.read.set()
        await until(lambda: bool(sent_starting(made.api, "Answer 1.")), "answer")
        await made.clock.advance(3 * AGAIN_AFTER_S)

    given = deps_given(monkeypatch)
    play(scene, act)
    assert noted == ["reading begins", "reading ends", "call begins", "call ends"]


def test_a_new_chat_goes_on_when_the_reading_it_waits_for_is_ended(
    short_tmp: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    scene = scene_on(short_tmp, monkeypatch, HERE)
    made, noted = scene.made, scene.model.noted
    aheads: list[ReadAhead] = []
    plain = ReadAhead.run

    async def noting(ahead: ReadAhead, new_chat: NewChat) -> None:
        aheads.append(ahead)
        await plain(ahead, new_chat)

    monkeypatch.setattr(ReadAhead, "run", noting)
    given = deps_given(monkeypatch)

    async def act() -> None:
        await until(lambda: noted == ["reading begins"], "read ahead")
        made.api.message("Hello.")
        await until_in_time(lambda: bool(given), made.clock, "start the chat")
        await made.clock.advance(1.0)
        # Another call, such as an offer's, starts with other text.
        async with aheads[0].call(ANY_CALL):
            pass
        await until(lambda: bool(sent_starting(made.api, "Answer 1.")), "answer")

    play(scene, act)
    assert noted[:3] == ["reading begins", "reading ends", "call begins"]


def test_a_job_ends_the_reading_before_its_own_call(
    short_tmp: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    scene = scene_on(short_tmp, monkeypatch, HERE)
    noted = scene.model.noted
    write_jobs(scene.made.folder, JOBS)

    async def act() -> None:
        await until(lambda: noted == ["reading begins"], "read ahead")
        await until_in_time(
            lambda: "call begins" in noted, scene.made.clock, "run the job"
        )
        # A job is sent other tools, so a new chat's are still to be read.
        scene.model.read.set()
        await until_in_time(
            lambda: noted.count("reading ends") == 2, scene.made.clock, "read again"
        )

    play(scene, act)
    assert noted[:3] == ["reading begins", "reading ends", "call begins"]


def test_nothing_is_read_while_you_have_all_work_paused(
    short_tmp: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    scene = scene_on(short_tmp, monkeypatch, HERE)
    clock = scene.made.clock
    paused = Owner(OWNER_ID, ZONE, paused_since=utc_text(clock.now()))
    assert write_owner(scene.made.folder, paused) is None

    async def act() -> None:
        await until_in_time(
            lambda: clock.seconds > 3 * LOOK_EVERY_S, clock, "let time go on"
        )

    play(scene, act)
    assert scene.model.noted == []


def test_an_error_in_the_reading_does_not_end_the_service(
    short_tmp: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    scene = scene_on(short_tmp, monkeypatch, HERE)
    asked: list[bool] = []

    async def broken(*_: object) -> None:
        asked.append(True)
        raise ValueError("made-up bug")

    monkeypatch.setattr(read_ahead, "new_chat_request", broken)

    async def act() -> None:
        await until(lambda: bool(asked), "begin to read")
        scene.made.api.message("Hello.")
        await until(lambda: bool(sent_starting(scene.made.api, "Answer 1.")), "answer")

    play(scene, act)


def test_a_reading_that_failed_is_tried_again_and_then_no_more(
    short_tmp: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    scene = scene_on(short_tmp, monkeypatch, HERE)
    clock, noted = scene.made.clock, scene.model.noted
    scene.model.failing = 1
    scene.model.read.set()

    async def act() -> None:
        await until(lambda: noted == ["reading begins", "reading ends"], "fail")
        await until_in_time(
            lambda: clock.seconds > 5 * AGAIN_AFTER_S, clock, "let time go on"
        )

    play(scene, act)
    assert noted == ["reading begins", "reading ends"] * 2


def test_a_first_word_that_makes_no_whole_reply_still_means_it_was_read(
    short_tmp: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    scene = scene_on(short_tmp, monkeypatch, HERE)
    clock, noted = scene.made.clock, scene.model.noted
    scene.model.breaks_off = True
    scene.model.read.set()

    async def act() -> None:
        await until(lambda: noted == ["reading begins", "reading ends"], "read")
        await until_in_time(
            lambda: clock.seconds > 3 * AGAIN_AFTER_S, clock, "let time go on"
        )

    play(scene, act)
    assert noted == ["reading begins", "reading ends"]


class Alone:
    """The reading by itself, which finds no settings to read from.

    `looks` holds the time of each try.
    """

    def __init__(self) -> None:
        self.clock = WaitingClock()
        self.quiet = True
        self.looks: list[float] = []
        self.ahead = ReadAhead(self.clock, lambda: self.quiet)

    async def new_chat(self) -> Failure:
        self.looks.append(self.clock.seconds)
        return NO_ANSWER


def test_nothing_is_read_while_other_work_goes_on() -> None:
    alone = Alone()
    alone.quiet = False

    async def whole() -> None:
        running = asyncio.ensure_future(alone.ahead.run(alone.new_chat))
        await alone.clock.advance(2 * LOOK_EVERY_S)
        assert alone.looks == []
        alone.quiet = True
        # A call of the model, as of a comment or an offer, holds it off too.
        async with alone.ahead.call(ANY_CALL):
            await alone.clock.advance(2 * LOOK_EVERY_S)
            assert alone.looks == []
        await alone.clock.advance(LOOK_EVERY_S)
        assert len(alone.looks) == 1
        running.cancel()

    asyncio.run(whole())


def test_a_reading_that_never_works_is_given_up() -> None:
    alone = Alone()

    async def whole() -> None:
        running = asyncio.ensure_future(alone.ahead.run(alone.new_chat))
        await alone.clock.advance(20 * AGAIN_AFTER_S)
        assert running.done()

    asyncio.run(whole())
    assert alone.looks == [try_ * AGAIN_AFTER_S for try_ in range(10)]
