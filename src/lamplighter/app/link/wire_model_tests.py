"""The wire of the tests of the models on this Mac."""

import functools
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from lamplighter.app.app_models import AppModelsParts, found_here, unfit
from lamplighter.app.config import Config
from lamplighter.app.link.own_parts import WireSources
from lamplighter.app.model_settings import ModelEntry
from lamplighter.app.model_test_run import (
    ModelTestParts,
    config_for,
    entry_of,
    reply_to,
)
from lamplighter.app.model_tests import ModelTests, ModelTestsParts
from lamplighter.ports.owner_records import ModelApp

# The file of what waits and of the results, and the folder the tests' chats
# are made in, both in the store's folder.
TESTS_FILE = "model_tests.json"
SCRATCH_FOLDER = "model-test"
type SettingsFor = Callable[[ModelApp, str], Awaitable[Config | None]]

# A model takes its file's size in memory, and its window comes on top.
_ROOM_PERCENT = 125


@dataclass(frozen=True)
class ModelTesting:
    """What the link's calls about the tests work on.

    `settings_for` gives the settings a model on this Mac is tested with, or
    None for one that is gone or that no chat can use. `has_room` says
    whether the Mac has memory left for a model of so many bytes beside what
    is open.
    """

    tests: ModelTests
    settings_for: SettingsFor
    has_room: Callable[[int], bool]


@dataclass(frozen=True)
class FreeMemory:
    """Reads how much of the Mac's memory is free, in percent, or None."""

    percent: Callable[[], int | None]


def wire_model_tests(sources: WireSources) -> ModelTesting | None:
    """Give the tests, in the service only: the reader asks no model."""
    running = sources.service
    apps = sources.built.find(AppModelsParts)
    built = sources.built.find(ModelTestParts)
    free = sources.built.find(FreeMemory)
    if running is None or apps is None or built is None or free is None:
        return None

    async def settings_for(app: ModelApp, name: str) -> Config | None:
        entry = _set_up(built.config, app, name) or await _offered(apps, app, name)
        return None if entry is None else config_for(built.config, entry)

    tests = ModelTests(
        ModelTestsParts(
            settings_for=settings_for,
            ask=functools.partial(reply_to, built),
            # No model is asked in safe mode, as no chat is.
            busy=lambda: running.safe or running.running.any(),
            clock=sources.clock,
            file=sources.folder / TESTS_FILE,
            scratch=sources.folder / SCRATCH_FOLDER,
        )
    )
    has_room = functools.partial(_has_room, free, apps.memory_bytes)
    return ModelTesting(tests, settings_for, has_room)


def _set_up(config: Config, app: ModelApp, name: str) -> ModelEntry | None:
    # One on a server that this repo's scripts start is in no app's list, so
    # its name in the settings stands for it.
    return next(
        (
            entry
            for entry in config.models
            if (app, name) == ("lamplighter", entry.name) and entry.local is not None
        ),
        None,
    )


async def _offered(apps: AppModelsParts, app: ModelApp, name: str) -> ModelEntry | None:
    for server in await found_here(apps, ()):
        for model in server.models:
            if (server.kind, model.name) == (app, name):
                why = unfit(server.kind, model, apps.memory_bytes)
                return None if why else entry_of(server, model, apps.memory_bytes)
    return None


def _has_room(free: FreeMemory, memory_bytes: int, size_bytes: int) -> bool:
    percent = free.percent()
    if percent is None:
        return False
    return size_bytes * _ROOM_PERCENT <= memory_bytes * percent
