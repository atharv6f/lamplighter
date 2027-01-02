"""A chat's own run code on a new store, with real tools and a real model.

Each `LiveChat` is one session on a store of its own in a temporary
folder, with the built-in tools behind the real wall on a work folder of
its own and web access closed. It runs on the settings' routes, or on one
model alone, and can run with some system texts taken out of the run's
spec, so a test can compare two prompts on the same code.
"""

import dataclasses
import os
import shutil
from collections.abc import AsyncGenerator, Awaitable, Callable, Sequence
from datetime import UTC
from pathlib import Path

from lamplighter.adapters import SystemClock, SystemIds
from lamplighter.adapters.builtin_tools import WebAccess, closed_web
from lamplighter.app.chat import Stores, run_spec, with_skills_here
from lamplighter.app.code_revision import REPO_ROOT, code_revision
from lamplighter.app.config import Config, load_config
from lamplighter.app.main import build_models, builtin_tooling, guarded, sqlite_stores
from lamplighter.app.model_set import ModelSet
from lamplighter.app.shared_work_folder import SharedWorkFolder
from lamplighter.app.tool_folders import make_tool_folders
from lamplighter.core import (
    ArtifactParts,
    Deps,
    Observers,
    Route,
    RunningSessions,
    RunSpec,
    Turned,
    run_turn,
)
from lamplighter.core.job_runs import JOB_SENDER
from lamplighter.core.sign_in_wait import SignInState, never_awaited
from lamplighter.ports import (
    JOBS_CHANNEL,
    AboutThing,
    Check,
    Clock,
    Event,
    Failure,
    Inbound,
    JobLedger,
    JobStore,
    ModelClient,
    ModelEvent,
    ModelProfile,
    ModelRequest,
    Secret,
    Sender,
    utc_text,
)
from tests.closed_at_end import close_at_end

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
    the settings' routes. `drop_texts` are system texts to take out of the
    run's spec, for a run under an older prompt. `web` is made-up web access, in
    place of none. `clock` is the time the chat goes by, in place of the Mac's.
    `kept_here` runs it as the service runs a chat on a model on this Mac.
    """

    def __init__(
        self,
        folder: Path,
        key: Secret,
        seed: Sequence[Path] = (),
        model: str | None = None,
        drop_texts: Sequence[str] = (),
        web: WebAccess | None = None,
        clock: Clock | None = None,
        kept_here: bool = False,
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
        self.clock: Clock = clock or SystemClock()
        opened = sqlite_stores(real / "store", self.config, self.clock, guarded(key))
        assert not isinstance(opened, Failure), opened
        self.stores: Stores = opened
        work = SharedWorkFolder(self.config.tools.work_dir)
        self.tooling = builtin_tooling(
            self.config, self.clock, web or closed_web(), work
        )(opened.blobs)
        close_at_end(self.tooling.close)
        if kept_here:
            self.tooling = with_skills_here(self.tooling, self.config)
        spec = run_spec(
            self.config, self.tooling, code_revision(REPO_ROOT), kept_here=kept_here
        )
        missing = [text for text in drop_texts if text not in spec.system_texts]
        assert not missing, "a text to take out is not in the run's spec"
        kept = tuple(text for text in spec.system_texts if text not in drop_texts)
        self.spec: RunSpec = dataclasses.replace(spec, system_texts=kept)
        # A test whose account ends its sign-in says here whether it was made.
        self.sign_in_state: Callable[[str, str], Awaitable[SignInState]] = never_awaited
        # The check of a job whose spec names one of its own.
        self.check: Check | None = None
        # What a run whose spec offers artifacts makes them with.
        self.artifacts: ArtifactParts | None = None
        # The chat's id, and for the run of a saved job, the saved jobs.
        self.session = SESSION
        self.jobs: JobLedger | None = None
        self.saved_jobs: JobStore | None = None

    def write(self, name: str, text: str) -> None:
        path = Path(self.config.tools.work_dir) / "notes" / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(text)

    async def say(
        self,
        models: ModelSet,
        native_id: str,
        text: str,
        skill: str | None = None,
        about: AboutThing | None = None,
    ) -> Turned:
        """Send one typed message and run the turn it starts, as the chat does."""
        at = utc_text(self.clock.now())
        return await self.take(
            models,
            Inbound(
                channel="terminal",
                native_id=native_id,
                conversation=self.session,
                sender=Sender(id="local", verified=True),
                kind="message",
                text=text,
                sent_at=at,
                received_at=at,
                skill=skill,
                about=about,
            ),
        )

    async def brief(
        self,
        models: ModelSet,
        key: str,
        text: str,
        outside: bool = False,
        skill: str | None = None,
    ) -> Turned:
        """Run a job's turn on its brief, which is due now, as the lanes do."""
        at = utc_text(self.clock.now())
        return await self.take(
            models,
            Inbound(
                channel=JOBS_CHANNEL,
                native_id=key,
                conversation=self.session,
                sender=JOB_SENDER,
                kind="message",
                text=text,
                sent_at=at,
                received_at=at,
                outside=outside,
                skill=skill,
            ),
        )

    async def take(self, models: ModelSet, inbound: Inbound) -> Turned:
        """Accept one message and run the turn it starts."""
        accepted = await self.stores.inbox.accept(inbound)
        assert not isinstance(accepted, Failure), accepted
        return await self.go_on(models)

    async def go_on(self, models: ModelSet) -> Turned:
        """Run the next turn with no new message, as after something it waited for."""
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
            # So the model is told the day, as it is in the app.
            zone=lambda: UTC,
            sign_in_state=self.sign_in_state,
            check=self.check,
            artifacts=self.artifacts,
            jobs=self.jobs,
            saved_jobs=self.saved_jobs,
        )
        return await run_turn(self.session, self.spec, deps)

    async def events(self) -> tuple[Event, ...]:
        read = await self.stores.log.read(self.session, 0)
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
