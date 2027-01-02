"""A chat that starts on a model on this Mac: no other model reads it.

The settings have a model on this Mac as the main one, and a frontier
model after it, or the other way round. Each model is a made-up one that
counts its calls.
"""

import asyncio
import dataclasses
import io
import threading
from pathlib import Path

import pytest

from lamplighter.adapters import ScriptedReply, SystemClock
from lamplighter.adapters.in_memory import (
    InMemoryBlobStore,
    InMemoryTraceCursor,
    InMemoryTraceSink,
)
from lamplighter.adapters.openai_chat import port_owner
from lamplighter.adapters.sqlite import SqliteEventLog, open_database
from lamplighter.app.chat import ChatParts, chat, run_spec
from lamplighter.app.config import Config, load_config
from lamplighter.app.config_record import config_record
from lamplighter.app.main import build_models, chat_parts, rollout_ledger
from lamplighter.app.model_set import ModelSet
from lamplighter.core import UPCASTERS
from lamplighter.core.harness_texts import private_no_model_notice
from lamplighter.ports import (
    Event,
    Failure,
    ModelRequest,
    NewEvent,
    TextPart,
    Usage,
    config_record_id,
    rollout_state,
)
from tests.ladder_kit import DOWN, SteeredHealth
from tests.model_by_request import ModelByRequest
from tests.no_reader import no_reader
from tests.redaction_kit import NO_SECRETS, made_up_key
from tests.rollout_kit import override
from tests.run_history import AT
from tests.service_kit import place_of
from tests.settings_text import with_local_first, with_paid_first
from tests.stub_tools import StubTools
from tests.terminal_kit import Keyboard, Screen, typed
from tests.test_chat_command import REVISION, SETTINGS, Saved, fill
from tests.tooling_kit import tooling_for, with_tool_folders
from tests.turn_parts_kit import same_models, same_tooling

USAGE = Usage(input_uncached=100, cache_read=0, cache_write=0, output=20)
CHAT_SECONDS = 20.0
SESSION = "kitchen"


def answered(said: str) -> ModelByRequest:
    def choose(request: ModelRequest) -> ScriptedReply:
        del request
        return ScriptedReply((TextPart(text=said),), "end", USAGE)

    return ModelByRequest(choose)


async def _nothing_to_close() -> None:
    pass


async def _closed(models: ModelSet) -> None:
    await models.close()


class Chat:
    """The settings, the two models and the tools of one test."""

    def __init__(self, tmp_path: Path, settings_text: str) -> None:
        self.folder = tmp_path
        self.config = self.change(settings_text)
        self.local = answered("From this Mac.")
        self.frontier = answered("From the frontier.")
        self.health = SteeredHealth()
        self.models = ModelSet(
            {"local": self.local, "frontier": self.frontier},
            {"local": self.health},
            _nothing_to_close,
        )
        self.tools = tooling_for(self.config, StubTools(SystemClock()))

    def change(self, settings_text: str) -> Config:
        """Put these settings in use, for the chats after this."""
        settings = self.folder / "settings.toml"
        settings.write_text(settings_text)
        config = with_tool_folders(load_config(settings), self.folder / "store")
        run = dataclasses.replace(config.run, model_max_output=1_000)
        self.config = dataclasses.replace(config, run=run)
        return self.config

    def _put_in_use(self) -> None:
        # The chat takes the config in use, as the store's ledger names it.
        own = config_record_id(config_record(self.config))
        ledger = rollout_ledger(self.config.store.dir)
        rows = asyncio.run(ledger.rows())
        assert not isinstance(rows, Failure), rows
        active = rollout_state(rows).active
        if active != own:
            assert asyncio.run(ledger.append(override(own, active))) is None

    def parts(
        self, keyboard: Keyboard, screen: Screen, errors: io.StringIO
    ) -> ChatParts:
        self._put_in_use()
        return chat_parts(
            self.config,
            place_of(self.config),
            same_models(self.models),
            same_tooling(self.tools),
            InMemoryTraceSink(),
            InMemoryTraceCursor(),
            keyboard.reader,
            screen,
            errors,
            REVISION,
            no_reader,
            NO_SECRETS,
        )

    def run(self, session: str | None) -> tuple[int, str, str]:
        screen, errors = Screen(), io.StringIO()
        keyboard = typed(b"Hello.\n")
        parts = self.parts(keyboard, screen, errors)
        timed_out = threading.Event()
        watchdog = threading.Timer(CHAT_SECONDS, timed_out.set)
        watchdog.start()
        try:
            code = chat(self.config, session, parts)
        finally:
            watchdog.cancel()
            keyboard.done()
        assert not timed_out.is_set(), "the chat did not end by itself"
        return code, screen.getvalue(), errors.getvalue()

    def events(self, session: str = SESSION) -> tuple[Event, ...]:
        connection = open_database(Path(self.config.store.dir) / "state.db", 5.0)
        assert not isinstance(connection, Failure), connection
        try:
            log = SqliteEventLog(connection, UPCASTERS, 100_000)
            events = asyncio.run(log.read(session, 0))
        finally:
            connection.close()
        assert not isinstance(events, Failure), events
        return events

    def ordinary_id(self) -> str:
        """Give the config id of these settings with the main model elsewhere."""
        tooling = self.tools(InMemoryBlobStore(10))
        return run_spec(self.config, tooling, REVISION, False).config_id


def started(events: tuple[Event, ...]) -> list[object]:
    return [e.payload["kept_here"] for e in events if e.type == "run_started"]


def tool_names(model: ModelByRequest) -> set[str]:
    return {spec.name for request in model.requests for spec in request.tools}


def test_a_chat_that_starts_here_uses_only_this_mac(tmp_path: Path) -> None:
    made = Chat(tmp_path, with_local_first())
    code, screen, errors = made.run(SESSION)
    assert (code, errors) == (0, "")
    assert "From this Mac." in screen
    assert (len(made.local.requests), len(made.frontier.requests)) == (1, 0)
    assert tool_names(made.local) == {
        "current_time",
        "wait",
        "explore",
        "research_web",
        "ask_you",
        "connect_app",
        "hand_over",
    }
    assert started(made.events()) == [True]


def test_a_chat_kept_here_stays_here_when_the_main_changes(
    tmp_path: Path,
) -> None:
    made = Chat(tmp_path, with_local_first())
    made.run(SESSION)
    made.change(with_paid_first())
    code, _, errors = made.run(SESSION)
    assert (code, errors) == (0, "")
    assert (len(made.local.requests), len(made.frontier.requests)) == (2, 0)
    assert tool_names(made.local) == {
        "current_time",
        "wait",
        "explore",
        "research_web",
        "ask_you",
        "connect_app",
        "hand_over",
    }
    assert started(made.events()) == [True, True]


def test_a_chat_that_starts_elsewhere_has_the_same_tools(tmp_path: Path) -> None:
    made = Chat(tmp_path, with_paid_first())
    code, _, _ = made.run(SESSION)
    assert code == 0
    assert (len(made.local.requests), len(made.frontier.requests)) == (0, 1)
    assert tool_names(made.frontier) == {
        "current_time",
        "wait",
        "explore",
        "research_web",
        "ask_you",
        "connect_app",
        "hand_over",
    }
    assert started(made.events()) == [False]


def test_starting_here_ends_an_open_run_elsewhere_as_changed_settings(
    tmp_path: Path,
) -> None:
    made = Chat(tmp_path, with_paid_first())
    ordinary = made.ordinary_id()
    made.change(with_local_first())

    async def open_run(saved: Saved) -> None:
        payload = {"config_id": ordinary, "trigger": "message", "kept_here": False}
        run = NewEvent(type="run_started", v=2, payload=payload, at=AT, run_id="r-1")
        assert await saved.log.append(SESSION, [run], 0) == 1

    fill(tmp_path, open_run)
    code, _, _ = made.run(SESSION)
    assert code == 0
    events = made.events()
    ends = [e.payload for e in events if e.type == "run_end"]
    assert ends == [
        {
            "reason": "failed",
            "detail": "config_changed",
            "second_look": [],
            "job_ending": None,
        },
        {"reason": "done", "detail": "", "second_look": [], "job_ending": None},
    ]
    assert started(events) == [False, True]
    assert (len(made.local.requests), len(made.frontier.requests)) == (1, 0)


def test_a_chat_kept_here_with_its_server_down_asks_no_other_model(
    tmp_path: Path,
) -> None:
    made = Chat(tmp_path, with_local_first())
    made.health.answer = DOWN
    code, screen, _ = made.run(SESSION)
    assert code == 0
    assert private_no_model_notice(1) in screen
    assert (made.local.requests, made.frontier.requests) == ([], [])
    assert "model_request" not in {e.type for e in made.events()}


@pytest.mark.mac
def test_the_repos_settings_keep_a_kept_chat_on_this_mac_with_its_server_stopped(
    tmp_path: Path,
) -> None:
    text = SETTINGS.read_text()
    paid = 'when = "always"\nmodels = ["frontier"]'
    assert text.count(paid) == 1
    first = 'when = "always"\nmodels = ["local", "frontier"]'
    made = Chat(tmp_path, text.replace(paid, first))
    (local,) = [e for e in made.config.models if e.local is not None]
    assert local.local is not None
    port = int(local.local.base_url.rsplit(":", 1)[1])
    # The check is of a stopped server: a running one would answer the call.
    assert port_owner(port, 5.0) is None, f"stop the server on port {port} first"
    built = build_models(made.config, made_up_key(), SystemClock())
    made.models = ModelSet(
        {**built.clients, "frontier": made.frontier}, built.health, built.close
    )
    try:
        code, screen, _ = made.run(SESSION)
    finally:
        asyncio.run(_closed(built))
    assert code == 0
    assert private_no_model_notice(1) in screen
    assert made.frontier.requests == []
    assert "model_request" not in {e.type for e in made.events()}
