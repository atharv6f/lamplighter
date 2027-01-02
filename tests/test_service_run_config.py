"""The service starts each run on the config the rollout names as the run starts."""

import asyncio
import dataclasses
import sqlite3
from collections.abc import Awaitable, Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

import pytest

from lamplighter.adapters import ScriptedReply
from lamplighter.adapters.fake_executor import FakeExecutor
from lamplighter.adapters.in_memory import InMemoryConfigStore, InMemoryRolloutLedger
from lamplighter.adapters.sqlite import SqliteEventLog, open_database
from lamplighter.app.chat import Tooling
from lamplighter.app.config import Config
from lamplighter.app.config_record import config_record
from lamplighter.app.job_tools_parts import JobToolsParts, PageToKeep
from lamplighter.app.model_set import ModelSet
from lamplighter.app.model_settings import ModelEntry, ServerPlace, YourServer
from lamplighter.app.own_files import ReadSkill
from lamplighter.app.send_places import FindPlaces
from lamplighter.app.service import EXIT_STORE, StoreTools, run_service
from lamplighter.app.service import store_tools as real_store_tools
from lamplighter.core import UPCASTERS
from lamplighter.core.harness_texts import CONFIG_REVERTED_NOTICE
from lamplighter.core.model_called import NamedModel
from lamplighter.ports import (
    RUN_END,
    RUN_STARTED,
    BlobStore,
    Event,
    Failure,
    JobStore,
    ModelRequest,
    OccurrenceRow,
    ToolProvider,
    config_record_id,
)
from scripts.made_up_jobs import write_jobs
from tests.ladder_kit import DOWN, SteeredHealth
from tests.model_by_request import assistant_turns
from tests.rollout_kit import override, reverted
from tests.service_kit import (
    USAGE,
    Served,
    answers,
    ended,
    in_use,
    sent_starting,
    served,
    stop_politely,
    until,
    until_in_time,
)
from tests.test_job_ticker import Health
from tests.test_service_caps import CURRENT_TIME
from tests.test_service_jobs import ledger_rows, session_events


def every_event(folder: Path) -> tuple[Event, ...]:
    connection = open_database(folder / "state.db", 5.0)
    assert isinstance(connection, sqlite3.Connection)
    try:
        found = asyncio.run(
            SqliteEventLog(connection, UPCASTERS, 4_194_304).tail(0, 500)
        )
    finally:
        connection.close()
    assert not isinstance(found, Failure), found
    return found


def started_on(folder: Path) -> list[object]:
    return [
        event.payload["portable_config_id"]
        for event in every_event(folder)
        if event.type == RUN_STARTED
    ]


def variant_of(config: Config) -> Config:
    """Give a config whose runs take one step fewer than `config`'s.

    Its first model names a real adapter, as a stored config must. Every
    model of the kits' chats and services is the kit's one client whatever
    its name.
    """
    first = config.default_model()
    profile = dataclasses.replace(first.profile, adapter="anthropic")
    models = tuple(
        dataclasses.replace(entry, profile=profile) if entry == first else entry
        for entry in config.models
    )
    run = dataclasses.replace(config.run, model_retries=config.run.model_retries + 1)
    return dataclasses.replace(config, models=models, run=run)


def with_a_model_of_ollama(config: Config) -> Config:
    """Give the config with one more model, which Ollama runs."""
    profile = dataclasses.replace(
        config.models[0].profile, adapter="ollama", cache_hints=0, stays_on_mac=True
    )
    yours = YourServer("ollama", "http://127.0.0.1:11434")
    added = ModelEntry("added", profile, None, None, yours=yours)
    return dataclasses.replace(config, models=(*config.models, added))


def stored_variant(made: Served) -> str:
    """Store a variant of the service's config, and give its id."""
    variant = variant_of(made.config)
    configs = made.parts.configs
    assert isinstance(configs, InMemoryConfigStore)
    stored = asyncio.run(configs.put(config_record(variant)))
    assert isinstance(stored, str), stored
    return stored


def append(made: Served, *rows: object) -> None:
    ledger = made.parts.rollout
    assert isinstance(ledger, InMemoryRolloutLedger)
    for row in rows:
        assert asyncio.run(ledger.append(row)) is None  # type: ignore[arg-type]


async def answered(made: Served, *texts: str) -> int:
    running = asyncio.ensure_future(run_service(made.config, made.parts))
    for number, text in enumerate(texts or ("Hello.",), start=1):
        made.api.message(text)
        # Two sends to Telegram are a second apart on the clock.
        await until_in_time(_answered(made, number), made.clock, "answer")
    stop_politely()
    return await ended(running)


def _answered(made: Served, number: int) -> Callable[[], bool]:
    # Each message is answered by a run of its own.
    return lambda: len(sent_starting(made.api, "Answer ")) >= number


def own_id(made: Served) -> str:
    return config_record_id(config_record(made.config))


def test_a_run_starts_on_the_config_made_active_after_the_service_started(
    short_tmp: Path,
) -> None:
    made = served(short_tmp)
    variant = stored_variant(made)
    append(made, override(variant, own_id(made)))
    built: list[str] = []
    models = made.parts.models

    def counted(config: Config) -> ModelSet:
        built.append(config_record_id(config_record(config)))
        return models(config)

    made = dataclasses.replace(
        made, parts=dataclasses.replace(made.parts, models=counted)
    )
    assert asyncio.run(answered(made, "Hello.", "Again.")) == 0
    assert started_on(made.folder) == [variant, variant]
    # Each config's parts are built once, the service's own at its start.
    assert built == [own_id(made), variant]


def test_a_run_starts_on_a_local_model_added_after_the_service_started(
    short_tmp: Path,
) -> None:
    made = served(short_tmp)
    variant = with_a_model_of_ollama(variant_of(made.config))
    stored = asyncio.run(made.parts.configs.put(config_record(variant)))
    assert isinstance(stored, str), stored
    append(made, override(stored, own_id(made)))
    place = ServerPlace(base_url="http://127.0.0.1:11434", server_dir="")
    parts = dataclasses.replace(made.parts, servers_now=lambda: {"added": place})
    made = dataclasses.replace(made, parts=parts)
    assert asyncio.run(answered(made)) == 0
    assert started_on(made.folder) == [stored]


async def told_of_models(made: Served) -> list[str]:
    """Give what the status says of the models on this Mac."""
    before = len(sent_starting(made.api, "Up since"))
    made.api.message("/status")
    await until_in_time(
        lambda: len(sent_starting(made.api, "Up since")) > before, made.clock, "say"
    )
    lines = sent_starting(made.api, "Up since")[-1].splitlines()
    return [line for line in lines if "answering" in line]


def test_a_message_is_answered_once_the_model_s_download_ends(short_tmp: Path) -> None:
    made = served(short_tmp)
    health = SteeredHealth(DOWN)
    names = [entry.name for entry in made.config.models]
    coming = [frozenset(entry.profile.model for entry in made.config.models)]

    def models(config: Config) -> ModelSet:
        checks = dict.fromkeys(names, health)
        return dataclasses.replace(made.parts.models(config), health=checks)

    parts = dataclasses.replace(made.parts, models=models, coming=lambda: coming[0])
    waits = dataclasses.replace(made, parts=parts)

    async def scene() -> int:
        running = asyncio.ensure_future(run_service(waits.config, waits.parts))
        waits.api.message("Hello.")
        await until_in_time(lambda: health.asked > 0, waits.clock, "ask the model")
        await waits.clock.advance(60.0)
        assert sent_starting(waits.api, "") == []
        assert await told_of_models(waits) == []
        coming[0], health.answer = frozenset(), None
        await until_in_time(_answered(waits, 1), waits.clock, "answer")
        await waits.clock.advance(60.0)
        assert "answering." in " ".join(await told_of_models(waits))
        stop_politely()
        return await ended(running)

    assert asyncio.run(scene()) == 0


@pytest.mark.parametrize("fetched", [True, False])
def test_you_are_told_a_model_is_down_only_once_it_was_fetched(
    short_tmp: Path, fetched: bool
) -> None:
    made = served(short_tmp)
    names = [entry.name for entry in made.config.models]
    health = SteeredHealth(DOWN)

    def models(config: Config) -> ModelSet:
        checks = dict.fromkeys(names, health)
        return dataclasses.replace(made.parts.models(config), health=checks)

    looks: list[None] = []

    def absent() -> frozenset[str]:
        looks.append(None)
        return frozenset() if fetched else frozenset(names)

    parts = dataclasses.replace(made.parts, models=models, not_fetched=absent)
    held = dataclasses.replace(made, parts=parts)

    async def scene() -> int:
        running = asyncio.ensure_future(run_service(held.config, held.parts))
        await until(lambda: bool(looks), "watch its models")
        for _ in range(5):
            await held.clock.advance(60.0)
        if fetched:
            # A second message waits its turn, and a stop would wait for it.
            await until_in_time(lambda: len(told()) == len(names), held.clock, "tell")
        stop_politely()
        return await ended(running)

    def told() -> list[str]:
        sent = sent_starting(held.api, "")
        return [text for text in sent if "is not answering" in text]

    assert asyncio.run(scene()) == 0
    assert len(told()) == (len(names) if fetched else 0)


def test_after_a_revert_the_next_run_starts_on_the_config_reverted_to(
    short_tmp: Path,
) -> None:
    made = served(short_tmp)
    variant = stored_variant(made)
    append(
        made,
        override(variant, own_id(made)),
        reverted(own_id(made), variant),
    )
    assert asyncio.run(answered(made)) == 0
    assert started_on(made.folder) == [own_id(made)]


def test_a_config_the_store_does_not_hold_stops_the_service(short_tmp: Path) -> None:
    made = served(short_tmp)
    append(made, override("e" * 64, own_id(made)))

    async def scene() -> int:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        made.api.message("Hello.")
        return await ended(running)

    assert asyncio.run(scene()) == EXIT_STORE
    assert made.model.requests == []


def test_a_run_cut_off_by_a_kill_carries_on_on_its_own_config_after_a_promotion(
    short_tmp: Path,
) -> None:
    made = served(short_tmp, held=True)
    variant = stored_variant(made)

    async def scene() -> int:
        first = asyncio.ensure_future(run_service(made.config, made.parts))
        made.api.message("Hello.")
        await until(lambda: made.model.begun == 1, "call the model")
        first.cancel()
        await asyncio.wait([first])
        # Another config is made active while the service is down.
        ledger = made.parts.rollout
        assert await ledger.append(override(variant, own_id(made))) is None
        made.model.release()
        second = asyncio.ensure_future(run_service(made.config, made.parts))
        await until(lambda: bool(sent_starting(made.api, "Answer 1.")), "answer")
        stop_politely()
        return await ended(second)

    assert asyncio.run(scene()) == 0
    assert started_on(made.folder) == [own_id(made)]
    ends = [e.payload for e in every_event(made.folder) if e.type == RUN_END]
    assert [(end["reason"], end["detail"]) for end in ends] == [("done", "")]


def test_a_polite_stop_ends_the_commands_of_every_config_built(
    short_tmp: Path,
) -> None:
    made = served(short_tmp)
    append(made, override(stored_variant(made), own_id(made)))
    executors: list[FakeExecutor] = []

    def kept(
        build: Callable[[Config, BlobStore], Tooling],
    ) -> Callable[[Config, BlobStore], Tooling]:
        def built(config: Config, blobs: BlobStore) -> Tooling:
            made = build(config, blobs)
            assert isinstance(made.executor, FakeExecutor)
            executors.append(made.executor)
            return made

        return built

    parts = made.parts
    made = dataclasses.replace(
        made,
        parts=dataclasses.replace(parts, tooling=kept(parts.tooling)),
    )
    assert asyncio.run(answered(made)) == 0
    # The tools of the service's own config, and of the one its run took.
    assert len(executors) == 2
    assert all(executor.killed_all for executor in executors)


# Every five minutes, so one is due within minutes of the clock's start.
KEPT_JOB = (
    'zone = "UTC"\n[[jobs]]\nid = "diary"\nevery_minutes = 5\n'
    'brief = "Read my made-up diary."\nprivate = true\nchannel = "terminal"\n'
)


def kept_job_run(
    made: Served, variant: str, health: Mapping[str, Health]
) -> OccurrenceRow:
    """Run the service until its kept job was let in or refused.

    `variant` is made the active config, and `health` holds its models'.
    """
    append(made, override(variant, own_id(made)))
    models = made.parts.models

    def with_local(config: Config) -> ModelSet:
        # Only the config made active has models to ask.
        built = models(config)
        if config_record_id(config_record(config)) != variant:
            return built
        return dataclasses.replace(built, health=health)

    made = dataclasses.replace(
        made, parts=dataclasses.replace(made.parts, models=with_local)
    )

    async def scene() -> int:
        write_jobs(made.folder, KEPT_JOB)
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        # Past the job's due time, and a while more for its run.
        for _ in range(400):
            await made.clock.advance(1.0)
            await asyncio.sleep(0.002)
        stop_politely()
        return await ended(running)

    assert asyncio.run(scene()) == 0
    (row,) = ledger_rows(made.folder)
    return row


def test_a_kept_job_may_start_when_the_active_configs_local_model_answers(
    short_tmp: Path,
) -> None:
    made = served(short_tmp)
    variant = stored_variant(made)
    row = kept_job_run(made, variant, {"local": Health(True)})
    # The job was let in and its run started on the active config. A job
    # refused at its start has no run. The kit's model does not stay on
    # this Mac, so the run itself then ends with no model to call.
    events = session_events(made.folder, row.session_id or "")
    assert started_on_events(events) == [variant]


def test_a_kept_job_is_refused_when_only_a_model_it_may_not_call_is_up(
    short_tmp: Path,
) -> None:
    made = served(short_tmp)
    main = made.config.routes[-1].models[0]
    health = {"local": Health(False), main: Health(True)}
    row = kept_job_run(made, stored_variant(made), health)
    assert (row.state, row.reason) == ("refused", "local_model_down")
    # It was refused before its start, not by a run that found no model.
    assert row.session_id is None or not session_events(made.folder, row.session_id)


def started_on_events(events: tuple[Event, ...]) -> list[object]:
    return [e.payload["portable_config_id"] for e in events if e.type == RUN_STARTED]


def asks_the_time(request: ModelRequest) -> ScriptedReply:
    """Ask for the time first, then answer."""
    if assistant_turns(request) == 0:
        return ScriptedReply((CURRENT_TIME,), "tool_calls", USAGE)
    return answers(request)


def test_a_run_open_on_a_config_a_revert_takes_out_of_use_ends(
    short_tmp: Path,
) -> None:
    made = served(short_tmp, asks_the_time, held=True)
    variant = stored_variant(made)

    async def scene() -> int:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        made.api.message("Hello.")
        await until(lambda: made.model.begun == 1, "call the model")
        # While its model call is out, the run's config is put back in use
        # and then reverted away from. The call asks for a tool, so the run
        # has a next step, and that step ends it.
        ledger = made.parts.rollout
        for row in (
            override(variant, own_id(made)),
            override(own_id(made), variant),
            reverted(variant, own_id(made)),
        ):
            assert await ledger.append(row) is None
        made.model.release()
        notice = CONFIG_REVERTED_NOTICE[:40]
        await until_in_time(
            lambda: bool(sent_starting(made.api, notice)), made.clock, "end the run"
        )
        stop_politely()
        return await ended(running)

    assert asyncio.run(scene()) == 0
    assert made.model.begun == 1
    ends = [e.payload for e in every_event(made.folder) if e.type == RUN_END]
    assert [(end["reason"], end["detail"]) for end in ends] == [
        ("failed", "config_reverted")
    ]


# Two jobs due within minutes, one by the skill in use and one by a gone one.
SKILL_JOBS = (
    'zone = "UTC"\n'
    '[[jobs]]\nid = "notes"\nevery_minutes = 5\nbrief = "Read my made-up notes."\n'
    'skill = "weekly-report"\n'
    '[[jobs]]\nid = "trips"\nevery_minutes = 5\nbrief = "Read my made-up trips."\n'
    'skill = "trip-plans"\n'
)


def with_a_skill(made: Served) -> Served:
    # The config in use holds one skill, as one the owner put in use does.
    text = "---\nname: weekly-report\ndescription: Writes a report.\n---\nDo it.\n"
    skill = ReadSkill("weekly-report", "Writes a report.", "Do it.\n", (), (), text)
    own = dataclasses.replace(made.config.own, skills=(skill,))
    config = dataclasses.replace(variant_of(made.config), own=own)
    configs = made.parts.configs
    assert isinstance(configs, InMemoryConfigStore)
    assert isinstance(asyncio.run(configs.put(config_record(config))), str)
    parts = dataclasses.replace(made.parts, rollout=in_use(config))
    return dataclasses.replace(made, parts=parts)


def test_a_job_s_run_is_told_its_skill_and_one_with_a_gone_skill_does_not_run(
    short_tmp: Path,
) -> None:
    made = with_a_skill(served(short_tmp))
    write_jobs(made.folder, SKILL_JOBS)

    async def scene() -> int:
        running = asyncio.ensure_future(run_service(made.config, made.parts))

        def both_told() -> bool:
            sent = made.api
            return bool(
                sent_starting(sent, "Answer 1.") and sent_starting(sent, "Job trips")
            )

        await until_in_time(both_told, made.clock, "run one job and refuse the other")
        stop_politely()
        return await ended(running)

    assert asyncio.run(scene()) == 0
    (refusal,) = sent_starting(made.api, "Job trips")
    assert "its skill trip-plans is not in use" in refusal
    asked = str(made.model.requests[0].messages)
    assert (
        "[Use the skill weekly-report for this message only. If its instructions are"
        " not above, load it before you answer.]" in asked
    )


def test_a_chat_s_job_tools_know_the_skills_of_the_config_in_use(
    short_tmp: Path,
) -> None:
    made = with_a_skill(served(short_tmp))
    checks: list[Callable[[str, bool], Awaitable[str | Failure | None]]] = []

    def job_tools(
        saved: JobStore,
        zone: Callable[[], str | None],
        phone: Callable[[], bool],
        accounts: Callable[[bool], Mapping[str, Sequence[str]]],
        skill_problem: Callable[[str, bool], Awaitable[str | Failure | None]],
        page_to_keep: PageToKeep,
        places: FindPlaces,
    ) -> ToolProvider:
        checks.append(skill_problem)
        return made.parts.job_tools(
            saved, zone, phone, accounts, skill_problem, page_to_keep, places
        )

    parts = dataclasses.replace(made.parts, job_tools=job_tools)

    async def scene() -> list[str | Failure | None]:
        running = asyncio.ensure_future(run_service(made.config, parts))
        await until_in_time(lambda: bool(checks), made.clock, "build its job tool")
        found = [
            await checks[0](name, False) for name in ("weekly-report", "trip-plans")
        ]
        stop_politely()
        assert await ended(running) == 0
        return found

    assert asyncio.run(scene()) == [
        None,
        "No skill named trip-plans is in use. The ones in use: weekly-report.",
    ]


def test_a_chat_can_give_a_job_the_models_of_the_config_in_use(
    short_tmp: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    made = with_a_skill(served(short_tmp))
    found: list[JobToolsParts] = []

    def store_tools(*given: Any) -> StoreTools:
        found.extend(each for each in given if isinstance(each, JobToolsParts))
        return real_store_tools(*given)

    monkeypatch.setattr("lamplighter.app.service.store_tools", store_tools)

    async def scene() -> Sequence[NamedModel] | Failure:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        await until_in_time(lambda: bool(found), made.clock, "build its job tools")
        models = await found[0].models()
        stop_politely()
        assert await ended(running) == 0
        return models

    models = asyncio.run(scene())
    assert not isinstance(models, Failure)
    assert [each.name for each in models] == [
        each.name for each in variant_of(made.config).models
    ]
