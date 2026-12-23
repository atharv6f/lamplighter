"""The tests of the models on this Mac through the link: listed, started, stopped."""

import asyncio
import dataclasses
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Never, cast

import pytest

from lamplighter.adapters import FakeModelServers
from lamplighter.app.app_models import AppModelsParts
from lamplighter.app.config import Config, load_config
from lamplighter.app.link import LinkService, OwnParts, WireSources
from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.model_tests import (
    MARKS,
    arrived_is_tested,
    chosen_is_tested,
    model_tests,
)
from lamplighter.app.link.wire_model_tests import (
    FreeMemory,
    ModelTesting,
    wire_model_tests,
)
from lamplighter.app.link.wiring import WIRES
from lamplighter.app.memory_probe import ProbeParts
from lamplighter.app.model_test_questions import QUESTIONS, Question
from lamplighter.app.model_test_run import ModelTestParts
from lamplighter.app.model_tests import ModelTests, ModelTestsParts
from lamplighter.core import RunningSessions
from lamplighter.ports import FoundModel, FoundServer
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_records import (
    LocalModelTest,
    ModelApp,
    ModelAssignFromAppParams,
    ModelTestsParams,
    ModelTestsReturns,
    Status,
)
from tests.config_kit import settings_file
from tests.link.test_link_service import FACTS_AT_START, STATUS
from tests.link.test_models import listed
from tests.link.version_kit import (
    VersionLink,
    done,
    refused,
    version_link,
    version_stores,
)
from tests.settings_text import GOOD, with_local
from tests.test_model_tests import TurnClock

GIB = 1024**3
SMALL = FoundModel("small", "Small", GIB, 131_072, True, True)
TALKER = dataclasses.replace(SMALL, name="talker", tools=False)
OLLAMA = FoundServer("ollama", "http://127.0.0.1:11434", "ready", (SMALL, TALKER))


def never() -> bool:
    return False


def link_on(folder: Path, room: Callable[[int], bool] | None = None) -> VersionLink:
    """Give a link whose tests ask a made-up model that knows each answer."""
    config = load_config(settings_file(folder))

    async def settings_for(app: ModelApp, name: str) -> Config | None:
        return config if (app, name) == ("ollama", "small") else None

    async def ask(config: Config, question: Question, folder: Path) -> str:
        del config, folder
        return question.right

    tests = ModelTests(
        ModelTestsParts(
            settings_for=settings_for,
            ask=ask,
            busy=never,
            clock=TurnClock(),
            file=folder / "model_tests.json",
            scratch=folder / "model-test",
            questions=QUESTIONS[:1],
        )
    )
    apps = AppModelsParts(FakeModelServers((OLLAMA,)), tuple, (), 64 * GIB)
    link = version_link(
        folder,
        stores=version_stores(folder),
        more=[apps, ModelTesting(tests, settings_for, room or (lambda size: True))],
    )
    link.draft_put_in_use()
    return link


def shown(context: LinkContext) -> ModelTestsReturns:
    async def read() -> ModelTestsReturns:
        found = await model_tests(context, ModelTestsParams())
        assert isinstance(found, ModelTestsReturns), found
        assert found.rev == await MARKS["model_tests"](context)
        return found

    return asyncio.run(read())


def states(link: VersionLink) -> dict[str, str]:
    return {test.name: test.state for test in shown(link.context).tests}


def test_a_test_is_started_listed_and_stopped(tmp_path: Path) -> None:
    link = link_on(tmp_path)
    before = shown(link.context)
    assert before.tests == ()
    assert link.act("model.test", app="ollama", name="small") == {"at_pos": 0}
    after = shown(link.context)
    assert after.tests == (
        LocalModelTest(
            app="ollama", name="small", state="waiting", done=0, of=1, result=None
        ),
    )
    assert after.rev != before.rev
    assert link.act("model.stop_test", app="ollama", name="small") == {"at_pos": 0}
    assert states(link) == {"small": "stopped"}
    # One that is stopped has nothing left to stop.
    refused(link.act("model.stop_test", app="ollama", name="small"), "no_such")


def test_a_model_no_chat_can_use_is_not_tested(tmp_path: Path) -> None:
    link = link_on(tmp_path)
    refused(link.act("model.test", app="ollama", name="gone"), "no_such")
    assert states(link) == {}


def test_a_service_that_tests_nothing_says_so(tmp_path: Path) -> None:
    link = version_link(tmp_path)
    assert shown(link.context).tests == ()
    for call in ("model.test", "model.stop_test"):
        refused(link.act(call, app="ollama", name="small"), "not_ready")


def test_a_model_is_tested_when_it_is_first_chosen(tmp_path: Path) -> None:
    link = link_on(tmp_path)
    for name, reason in (("talker", "bad_request"), ("small", None)):
        chosen = link.act(
            "model.assign_from_app",
            app="ollama",
            name=name,
            use="main",
            rev=listed(link).rev,
        )
        if reason is None:
            done(chosen)
        else:
            refused(chosen, reason)
            assert states(link) == {}
    assert states(link) == {"small": "waiting"}


def test_a_choice_that_was_refused_starts_no_test(tmp_path: Path) -> None:
    link = link_on(tmp_path)
    params = ModelAssignFromAppParams(
        request_id="req-1", use="main", app="ollama", name="small", rev="made-up"
    )
    told = {"refusal": {"reason": "changed_since_shown"}}
    asyncio.run(chosen_is_tested(link.context, params, cast(JsonObject, told)))
    assert states(link) == {}


def test_a_model_chosen_again_is_not_tested_again(tmp_path: Path) -> None:
    link = link_on(tmp_path)
    testing = link.context.own.get(ModelTesting)
    testing.tests.begin("ollama", "small")
    testing.tests.stop("ollama", "small")
    rev = listed(link).rev
    done(
        link.act(
            "model.assign_from_app", app="ollama", name="small", use="main", rev=rev
        )
    )
    assert states(link) == {"small": "stopped"}


@pytest.mark.parametrize("room", [True, False])
def test_a_downloaded_model_is_tested_if_the_mac_has_room(
    tmp_path: Path, room: bool
) -> None:
    sizes: list[int] = []

    def has_room(size: int) -> bool:
        sizes.append(size)
        return room

    link = link_on(tmp_path, has_room)
    for part in (1, 2):
        (tmp_path / f"big-0000{part}-of-00002.gguf").write_bytes(b"12345")
    file = str(tmp_path / "big-00001-of-00002.gguf")
    arrived_is_tested(link.context.own.get(ModelTesting), file)
    assert sizes == [10]
    assert states(link) == ({file: "waiting"} if room else {})


def test_the_tests_run_while_the_link_does_and_those_who_watch_are_told(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    link = link_on(tmp_path)
    told: list[object] = []
    monkeypatch.setattr(link.context.signals, "collections_changed", told.append)

    async def status() -> Status:
        return STATUS

    context = dataclasses.replace(link.context, status=status)
    service = LinkService(context, FACTS_AT_START, (), link.runner)
    link.act("model.test", app="ollama", name="small")

    async def scene() -> None:
        running = asyncio.ensure_future(service.until_failed())
        while states_now(link) != ["tested"]:
            assert not running.done()
            await asyncio.sleep(0)
        running.cancel()
        await asyncio.gather(running, return_exceptions=True)

    asyncio.run(asyncio.wait_for(scene(), 5))
    assert ("model_tests",) in told


def states_now(link: VersionLink) -> list[str]:
    return [test.state for test in link.context.own.get(ModelTesting).tests.all()]


# The wire.


def wired(
    tmp_path: Path, free: int | None = 50, text: str = GOOD
) -> tuple[ModelTesting, WireSources]:
    config = load_config(settings_file(tmp_path, text))
    built = OwnParts(
        [
            AppModelsParts(FakeModelServers((OLLAMA,)), tuple, (), 64 * GIB),
            # Nothing is asked here, so no chat is built.
            ModelTestParts(cast(ProbeParts, None), _no_tools, config),
            FreeMemory(lambda: free),
        ]
    )
    running = SimpleNamespace(safe=False, running=RunningSessions())
    sources = cast(
        WireSources,
        SimpleNamespace(
            service=running, built=built, folder=tmp_path, clock=TurnClock()
        ),
    )
    testing = wire_model_tests(sources)
    assert testing is not None
    return testing, sources


def _no_tools(*args: object) -> Never:
    raise AssertionError(f"a test built tools: {args}")


def test_only_the_service_tests_models(tmp_path: Path) -> None:
    _, sources = wired(tmp_path)
    reader = SimpleNamespace(**{**vars(sources), "service": None})
    assert wire_model_tests(cast(WireSources, reader)) is None
    assert wire_model_tests in WIRES


def test_only_a_model_a_chat_can_use_is_tested(tmp_path: Path) -> None:
    testing, _ = wired(tmp_path)

    async def scene() -> None:
        found = await testing.settings_for("ollama", "small")
        assert found is not None and found.models[0].profile.model == "small"
        assert await testing.settings_for("ollama", "talker") is None
        assert await testing.settings_for("lm_studio", "small") is None

    asyncio.run(scene())


def test_a_model_on_a_server_of_the_scripts_is_tested_by_its_settings_name(
    tmp_path: Path,
) -> None:
    testing, sources = wired(tmp_path, text=with_local(GOOD))
    models = sources.built.get(ModelTestParts).config.models
    [own] = [entry for entry in models if entry.local is not None]
    hosted = next(entry for entry in models if not entry.profile.stays_on_mac)

    async def scene() -> None:
        found = await testing.settings_for("lamplighter", own.name)
        assert found is not None and found.models == (own,)
        assert await testing.settings_for("ollama", own.name) is None
        # A paid model is never asked.
        assert await testing.settings_for("lamplighter", hosted.name) is None

    asyncio.run(scene())


@pytest.mark.parametrize(
    ("free", "size", "fits"),
    # Half of 64 GiB is free, and a model takes a quarter more than its file.
    [(50, 25 * GIB, True), (50, 26 * GIB, False), (None, 1, False)],
)
def test_a_model_has_room_beside_what_is_open(
    tmp_path: Path, free: int | None, size: int, fits: bool
) -> None:
    testing, _ = wired(tmp_path, free)
    assert testing.has_room(size) is fits


@pytest.mark.parametrize("why", ["chat", "safe"])
def test_no_model_is_asked_beside_a_chat_or_in_safe_mode(
    tmp_path: Path, why: str
) -> None:
    testing, sources = wired(tmp_path)
    service = sources.service
    assert service is not None
    if why == "chat":
        assert service.running.begin("sess-a")
    else:
        service.safe = True  # type: ignore[misc]
    testing.tests.begin("ollama", "small")

    async def scene() -> None:
        running = asyncio.ensure_future(testing.tests.run(lambda: None))
        for _ in range(200):
            await asyncio.sleep(0)
        assert not running.done()
        running.cancel()
        await asyncio.gather(running, return_exceptions=True)

    # A question would build tools, which end the test here.
    asyncio.run(asyncio.wait_for(scene(), 5))
    assert testing.tests.all()[0].state == "waiting"
