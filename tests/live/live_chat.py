"""A chat's own run code on a new store, with real tools and a real model.

Each `LiveChat` is one session on a store of its own in a temporary
folder, with the built-in tools behind the real wall on a work folder of
its own and web access closed. It runs on the settings' routes, or on one
model alone, and can run with the facts about Lamplighter taken out or
put in place of the code's, so a test can compare two prompts on the same
code.
"""

import dataclasses
import os
import shutil
from collections.abc import AsyncGenerator, Sequence
from pathlib import Path

from lamplighter.adapters import SystemClock, SystemIds
from lamplighter.adapters.builtin_tools import closed_web
from lamplighter.app.chat import Stores, run_spec
from lamplighter.app.code_revision import REPO_ROOT, code_revision
from lamplighter.app.config import Config, load_config
from lamplighter.app.main import build_models, builtin_tooling, guarded, sqlite_stores
from lamplighter.app.model_set import ModelSet
from lamplighter.app.tool_folders import make_tool_folders
from lamplighter.core import (
    Deps,
    Observers,
    Route,
    RunningSessions,
    RunSpec,
    TurnEnd,
    Waiting,
    run_turn,
)
from lamplighter.core.harness_texts import ABOUT_LAMPLIGHTER
from lamplighter.ports import (
    Event,
    Failure,
    Inbound,
    ModelClient,
    ModelEvent,
    ModelProfile,
    ModelRequest,
    Secret,
    Sender,
    utc_text,
)

SETTINGS = REPO_ROOT / "lamplighter.toml"
SESSION = "live-chat"


class Recording:
    """The real model, with each request it was sent noted. Satisfies ModelClient."""

    def __init__(self, live: ModelClient) -> None:
        self._live = live
        self.requests: list[ModelRequest] = []

    @property
    def profile(self) -> ModelProfile:
        return self._live.profile

    async def stream(self, request: ModelRequest) -> AsyncGenerator[ModelEvent]:
        self.requests.append(request)
        async for event in self._live.stream(request):
            yield event

    async def count_tokens(self, request: ModelRequest) -> int | Failure:
        return await self._live.count_tokens(request)


class LiveChat:
    """One session on a new store in `folder`, with real tools and the real model.

    `model` names one model of the settings to run on alone, in place of
    the settings' routes. `facts`, when given, are the texts put in place of
    the facts about Lamplighter, for a run under another prompt: none takes
    them out, and with them the line after them that names the tools the
    session lacks.
    """

    def __init__(
        self,
        folder: Path,
        key: Secret,
        seed: Sequence[Path] = (),
        model: str | None = None,
        facts: Sequence[str] | None = None,
    ) -> None:
        real = Path(os.path.realpath(folder))
        loaded = load_config(SETTINGS)
        tools = dataclasses.replace(
            loaded.tools,
            work_dir=str(real / "work"),
            scratch_dir=str(real / "scratch"),
        )
        store = dataclasses.replace(loaded.store, dir=str(real / "store"))
        routes = loaded.routes
        if model is not None:
            routes = (Route(id="only", when="always", models=(model,)),)
        self.config: Config = dataclasses.replace(
            loaded, store=store, tools=tools, routes=routes
        )
        assert self.config.memory.enabled
        assert make_tool_folders(self.config.tools) is None
        items = real / "store" / "memory" / "items"
        items.mkdir(mode=0o700, parents=True)
        for found in seed:
            shutil.copyfile(found, items / found.name)
        self.key = key
        self.clock = SystemClock()
        opened = sqlite_stores(real / "store", self.config, self.clock, guarded(key))
        assert not isinstance(opened, Failure), opened
        self.stores: Stores = opened
        self.tooling = builtin_tooling(self.config, self.clock, closed_web())(
            opened.blobs
        )
        spec = run_spec(
            self.config, self.tooling, code_revision(REPO_ROOT), private=False
        )
        self.spec: RunSpec = spec if facts is None else _with_facts(spec, tuple(facts))

    def write(self, name: str, text: str) -> None:
        path = Path(self.config.tools.work_dir) / "notes" / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(text)

    async def say(
        self, models: ModelSet, native_id: str, text: str
    ) -> TurnEnd | Waiting | Failure | None:
        """Send one typed message and run the turn it starts, as the chat does."""
        at = utc_text(self.clock.now())
        accepted = await self.stores.inbox.accept(
            Inbound(
                channel="terminal",
                native_id=native_id,
                conversation=SESSION,
                sender=Sender(id="local", verified=True),
                kind="message",
                text=text,
                sent_at=at,
                received_at=at,
            )
        )
        assert not isinstance(accepted, Failure), accepted
        deps = Deps(
            log=self.stores.log,
            inbox=self.stores.inbox,
            outbox=self.stores.outbox,
            models=models.clients,
            health=models.health,
            tools=self.tooling.tools,
            ledger=self.stores.ledger,
            blobs=self.stores.blobs,
            memory=self.stores.memory,
            clock=self.clock,
            ids=SystemIds(),
            observers=Observers(),
            running=RunningSessions(),
            looks_secret=self.stores.looks_secret,
        )
        return await run_turn(SESSION, self.spec, deps)

    async def events(self) -> tuple[Event, ...]:
        read = await self.stores.log.read(SESSION, 0)
        assert not isinstance(read, Failure), read
        return read

    def recorded(self) -> tuple[ModelSet, Recording]:
        models = build_models(self.config, self.key, self.clock)
        name = self.config.default_model().name
        recording = Recording(models.clients[name])
        clients = {**models.clients, name: recording}
        return dataclasses.replace(models, clients=clients), recording


def cost(events: Sequence[Event]) -> float:
    """Give the dollars the events' model calls cost, as the store saved them."""
    spent = [event.payload.get("cost_micro_dollars") for event in events]
    return sum(each for each in spent if isinstance(each, int)) / 1_000_000


def _with_facts(spec: RunSpec, facts: tuple[str, ...]) -> RunSpec:
    # The line of tools the session lacks is put after the facts in each
    # request, and only when the code's facts are there, so it goes with
    # them.
    texts = spec.system_texts
    at = texts.index(ABOUT_LAMPLIGHTER)
    return dataclasses.replace(
        spec, system_texts=(*texts[:at], *facts, *texts[at + 1 :])
    )
