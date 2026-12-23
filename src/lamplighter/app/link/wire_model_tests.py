"""The wire of the tests of the models on this Mac."""

import functools
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from lamplighter.app.app_models import AppModelsParts, found_here, unfit
from lamplighter.app.config import Config
from lamplighter.app.link.own_parts import WireSources
from lamplighter.app.model_test_run import ModelTestParts, config_for, reply_to
from lamplighter.app.model_tests import ModelTests, ModelTestsParts
from lamplighter.ports import FoundModel, FoundServer
from lamplighter.ports.owner_records import ModelApp

# The file of what waits and of the results, and the folder the tests' chats
# are made in, both in the store's folder.
TESTS_FILE = "model_tests.json"
SCRATCH_FOLDER = "model-test"
type Find = Callable[[ModelApp, str], Awaitable[tuple[FoundServer, FoundModel] | None]]

# A model takes its file's size in memory, and its window comes on top.
_ROOM_PERCENT = 125


@dataclass(frozen=True)
class ModelTesting:
    """What the link's calls about the tests work on.

    `find` gives a model on this Mac that a chat can use, with its app, or
    None. `has_room` says whether the Mac has memory left for a model of so
    many bytes beside what is open.
    """

    tests: ModelTests
    find: Find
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
    find = functools.partial(_usable, apps)

    async def settings_for(app: ModelApp, name: str) -> Config | None:
        found = await find(app, name)
        if found is None:
            return None
        return config_for(built.config, *found, apps.memory_bytes)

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
    return ModelTesting(tests, find, has_room)


async def _usable(
    apps: AppModelsParts, app: ModelApp, name: str
) -> tuple[FoundServer, FoundModel] | None:
    for server in await found_here(apps, ()):
        for model in server.models:
            if (server.kind, model.name) == (app, name):
                why = unfit(server.kind, model, apps.memory_bytes)
                return None if why else (server, model)
    return None


def _has_room(free: FreeMemory, memory_bytes: int, size_bytes: int) -> bool:
    percent = free.percent()
    if percent is None:
        return False
    return size_bytes * _ROOM_PERCENT <= memory_bytes * percent
