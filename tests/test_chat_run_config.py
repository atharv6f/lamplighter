"""A chat starts each run on the config the rollout names as the run starts."""

import asyncio
import dataclasses
import threading
from collections.abc import Callable
from pathlib import Path

import pytest

from lamplighter.adapters import FakeExecutor, ScriptedReply
from lamplighter.app.chat import ChatConfigs, ChatParts, Stores, Tooling
from lamplighter.app.config import Config
from lamplighter.app.config_record import config_record
from lamplighter.app.main import config_store, rollout_ledger
from lamplighter.app.model_set import ModelSet
from lamplighter.app.progress import progress_lines
from lamplighter.app.tool_folders import make_tool_folders
from lamplighter.core import TurnParts
from lamplighter.ports import RUN_END, BlobStore, ModelRequest, config_record_id
from tests.rollout_kit import override
from tests.terminal_kit import Keyboard, Screen, typed
from tests.test_chat_command import USAGE, answers, chat_with, config_in, parts_for
from tests.test_service_caps import CURRENT_TIME
from tests.test_service_run_config import every_event, started_on_events, variant_of
from tests.turn_parts_kit import make_active


def own_id(config: Config) -> str:
    return config_record_id(config_record(config))


def stored_variant(config: Config) -> str:
    """Store a variant of `config` in its store, and give its id."""
    found = asyncio.run(
        config_store(config.store.dir).put(config_record(variant_of(config)))
    )
    assert isinstance(found, str), found
    return found


def promote(config: Config, to: str) -> None:
    """Make `to` active over `config`, from a thread of its own.

    As by `lamplighter config use` in another process: the chat's own loop
    may be busy with the call that asks for this.
    """
    row = override(to, own_id(config))
    writer = threading.Thread(
        target=lambda: asyncio.run(rollout_ledger(config.store.dir).append(row))
    )
    writer.start()
    writer.join()


def test_a_chats_next_run_starts_on_the_config_made_active_during_a_run(
    tmp_path: Path,
) -> None:
    config = config_in(tmp_path)
    make_active(config)
    variant = stored_variant(config)
    built: list[str] = []
    calls: list[ModelRequest] = []

    def promoted_during_the_first_call(request: ModelRequest) -> ScriptedReply:
        calls.append(request)
        if len(calls) > 1:
            return answers(request)
        # The first run asks for a tool, so it has a step after the row.
        promote(config, variant)
        return ScriptedReply((CURRENT_TIME,), "tool_calls", USAGE)

    def counted(parts: ChatParts) -> ChatParts:
        models = parts.models

        def each(made: Config) -> ModelSet:
            built.append(made.stored_as or own_id(made))
            return models(made)

        return dataclasses.replace(parts, models=each)

    keyboard = Keyboard()

    def person(screen: Screen) -> None:
        if screen.wait_for("> "):
            keyboard.type(b"Hello.\n")
        if screen.wait_for("Answer 2."):
            keyboard.type(b"Again.\n")
            screen.wait_for("Answer 3.")
        keyboard.close()

    code, screen, errors = chat_with(
        tmp_path,
        keyboard,
        choose=promoted_during_the_first_call,
        person=person,
        config=config,
        changed=counted,
    )
    assert (code, errors) == (0, ""), screen
    # The run open when the row landed kept its config to its end, and the
    # next run took the config made active.
    events = every_event(Path(config.store.dir))
    assert started_on_events(events) == [own_id(config), variant]
    ends = [
        (e.payload["reason"], e.payload["detail"]) for e in events if e.type == RUN_END
    ]
    assert ends == [("done", ""), ("done", "")]
    # Each config's parts are built once, the chat's own at its start.
    assert built == [own_id(config), variant]


class Crashed(Exception):
    """Stands in for a kill of the chat in the middle of a model call."""


SESSION_ID = "0123456789abcdef"


def test_a_run_cut_off_carries_on_on_its_own_config_after_a_promotion(
    tmp_path: Path,
) -> None:
    config = config_in(tmp_path)
    make_active(config)
    variant = stored_variant(config)

    def promoted_then_cut_off(request: ModelRequest) -> ScriptedReply:
        promote(config, variant)
        raise Crashed

    with pytest.raises(Crashed):
        chat_with(
            tmp_path,
            typed(b"Hello.\n"),
            session=SESSION_ID,
            choose=promoted_then_cut_off,
            config=config,
        )
    keyboard = Keyboard()

    def person(screen: Screen) -> None:
        # The open run is carried on first, and the new line after it.
        if screen.wait_for("Answer 1."):
            keyboard.type(b"Again.\n")
            screen.wait_for("Answer 2.")
        keyboard.close()

    code, screen, errors = chat_with(
        tmp_path, keyboard, session=SESSION_ID, person=person, config=config
    )
    assert (code, errors) == (0, ""), screen
    events = every_event(Path(config.store.dir))
    assert started_on_events(events) == [own_id(config), variant]
    ends = [e.payload for e in events if e.type == RUN_END]
    assert [(end["reason"], end["detail"]) for end in ends] == [("done", "")] * 2


class Noted:
    """Chat configs on a real store, noting each tooling they build."""

    def __init__(self, tmp_path: Path, private: bool) -> None:
        self.config = config_in(tmp_path)
        make_active(self.config)
        # The chat makes them before it builds any tools.
        assert make_tool_folders(self.config.tools) is None
        keyboard = Keyboard()
        made = parts_for(self.config, keyboard, Screen(), Screen())
        keyboard.done()
        self.executors: list[FakeExecutor] = []
        self.private: list[bool] = []
        parts = dataclasses.replace(
            made,
            tooling=self._noted(made.tooling, False),
            private_tooling=self._noted(made.private_tooling, True),
        )
        folder = Path(self.config.store.dir)
        stores = parts.open_stores(folder)
        assert isinstance(stores, Stores), stores
        self.stores = stores
        self.configs = ChatConfigs(
            stores, private, parts, progress_lines(lambda line: None), lambda _: None
        )
        build = parts.private_tooling if private else parts.tooling
        self.first = self.configs.start_on(
            self.config, build(self.config, stores.blobs)
        )

    def _noted(
        self, build: Callable[[Config, BlobStore], Tooling], private: bool
    ) -> Callable[[Config, BlobStore], Tooling]:
        def tooling(config: Config, blobs: BlobStore) -> Tooling:
            made = build(config, blobs)
            assert isinstance(made.executor, FakeExecutor)
            self.executors.append(made.executor)
            self.private.append(private)
            return made

        return tooling

    def next_turn(self) -> TurnParts:
        found = asyncio.run(self.configs(()))
        assert isinstance(found, TurnParts), found
        return found


def test_each_config_is_built_once_and_a_leaving_chat_ends_all_their_commands(
    tmp_path: Path,
) -> None:
    noted = Noted(tmp_path, private=False)
    try:
        assert noted.next_turn() is noted.first
        variant = stored_variant(noted.config)
        promote(noted.config, variant)
        later = noted.next_turn()
        assert later.spec.portable_config_id == variant
        assert noted.next_turn() is later
        assert len(noted.executors) == 2
        noted.configs.kill_all()
        assert all(executor.killed_all for executor in noted.executors)
    finally:
        noted.stores.close()


def test_a_private_chat_builds_every_config_with_the_web_closed(
    tmp_path: Path,
) -> None:
    noted = Noted(tmp_path, private=True)
    try:
        variant = stored_variant(noted.config)
        promote(noted.config, variant)
        later = noted.next_turn()
        assert (later.spec.portable_config_id, later.spec.private) == (variant, True)
        assert noted.private == [True, True]
    finally:
        noted.stores.close()
