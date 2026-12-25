"""You start a chat on what is open: a job, a saved fact or a skill."""

from dataclasses import replace
from pathlib import Path
from typing import Any, cast

import pytest

from lamplighter.adapters.in_memory import InMemoryRolloutLedger
from lamplighter.adapters.sqlite import SqliteJobLedger
from lamplighter.app.link import ACTS, JobsParts, OwnParts
from lamplighter.app.link.wire_memory import MemoryParts
from lamplighter.core import NO_JOBS, JobsReading
from lamplighter.ports import (
    AboutThing,
    Failure,
    Inbound,
    MemoryItem,
    MemoryStatus,
    ScheduledJob,
)
from lamplighter.ports import owner_records as records
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_link import Refusal
from tests.link.chat_kit import CLIENT, ChatBench, chat_bench, run
from tests.link.memory_link import memory_bench
from tests.link.version_kit import in_use_link
from tests.memory_kit import by_command
from tests.schedule_kit import RUN_LIMITS, job, jobs_file

NOTES = job("notes", every_minutes=60)
FACT_ID = "m-0123456789ab"
WORDS = "The made-up shop closes at six."


def _with(bench: ChatBench, *parts: object) -> None:
    own = OwnParts([bench.parts, *parts])
    bench.context = replace(bench.context, own=own)


def _jobs(bench: ChatBench, *in_force: ScheduledJob) -> None:
    reading = JobsReading(jobs_file(*in_force), None, None) if in_force else NO_JOBS
    ledger = SqliteJobLedger(bench.connection)
    rollout = InMemoryRolloutLedger()
    _with(bench, JobsParts(ledger, lambda: reading, Path(), RUN_LIMITS, rollout))


def _facts(bench: ChatBench, *items: MemoryItem) -> None:
    _with(bench, memory_bench(*items).context.own.get(MemoryParts))


def _start(
    bench: ChatBench, kind: records.AboutKind, thing_id: str, **more: Any
) -> object:
    about = records.OpenThing(about_kind=kind, id=thing_id)
    params = records.SessionStartParams(
        text="Why this?", private=False, about=about, request_id="req-1", **more
    )
    return run(bench.runner(ACTS).run("session.start", params, CLIENT))


def _saved(bench: ChatBench) -> list[Inbound]:
    pending = run(bench.inbox.pending())
    assert not isinstance(pending, Failure), pending
    return [entry.inbound for entry in pending]


@pytest.fixture
def bench(tmp_path: Path) -> ChatBench:
    return chat_bench(tmp_path)


def test_a_chat_on_a_job_names_the_job(bench: ChatBench) -> None:
    _jobs(bench, NOTES)
    assert isinstance(_start(bench, "job", "notes"), dict)
    (row,) = _saved(bench)
    assert (row.about, row.private) == (AboutThing("job", "notes"), False)


def test_a_chat_on_a_private_job_is_private(bench: ChatBench) -> None:
    _jobs(bench, replace(NOTES, private=True))
    answer = _start(bench, "job", "notes")
    assert isinstance(answer, dict), answer
    session = cast(JsonObject, cast(JsonObject, answer)["session"])
    assert session["private"] is True
    assert [row.private for row in _saved(bench)] == [True]


@pytest.mark.parametrize("tainted", [False, True])
def test_a_chat_on_a_fact_holds_its_words_from_the_store(
    bench: ChatBench, tainted: bool
) -> None:
    _facts(bench, by_command(FACT_ID, WORDS, tainted=tainted))
    assert isinstance(_start(bench, "fact", FACT_ID), dict)
    (row,) = _saved(bench)
    assert row.about == AboutThing("fact", FACT_ID, words=WORDS, outside=tainted)
    assert not row.private


def test_a_chat_on_a_private_fact_is_private(bench: ChatBench) -> None:
    _facts(bench, by_command(FACT_ID, WORDS, private=True))
    assert isinstance(_start(bench, "fact", FACT_ID), dict)
    assert [row.private for row in _saved(bench)] == [True]


def test_a_chat_on_a_skill_names_the_skill(bench: ChatBench, tmp_path: Path) -> None:
    link = in_use_link(tmp_path / "version")
    kept = link.act(
        "skill.save",
        name="careful",
        description="Care.",
        text="Read.\n",
        skill_rev=None,
    )
    assert isinstance(kept, dict), kept
    _with(bench, link.stores)
    assert isinstance(_start(bench, "skill", "careful"), dict)
    assert [row.about for row in _saved(bench)] == [AboutThing("skill", "careful")]


def test_a_skill_not_in_use_starts_no_chat(bench: ChatBench, tmp_path: Path) -> None:
    _with(bench, in_use_link(tmp_path / "version").stores)
    _refused(_start(bench, "skill", "other"), "This skill is not in use any more")
    assert _saved(bench) == []


def _refused(found: object, start: str) -> None:
    assert isinstance(found, Refusal), found
    assert found.reason == "no_such"
    assert found.message.text.startswith(start)


@pytest.mark.parametrize("in_force", [(), (NOTES,)])
def test_a_job_that_is_gone_starts_no_chat(
    bench: ChatBench, in_force: tuple[ScheduledJob, ...]
) -> None:
    _jobs(bench, *in_force)
    _refused(_start(bench, "job", "gone"), "This job is not there any more")
    assert _saved(bench) == []


@pytest.mark.parametrize("status", [None, "forgotten", "rejected"])
def test_a_fact_you_no_longer_keep_starts_no_chat(
    bench: ChatBench, status: MemoryStatus | None
) -> None:
    kept = () if status is None else (by_command(FACT_ID, WORDS, status=status),)
    _facts(bench, *kept)
    _refused(_start(bench, "fact", FACT_ID), "This fact is not kept any more")
    assert _saved(bench) == []


def test_a_fact_that_waits_for_your_yes_can_be_asked_about(bench: ChatBench) -> None:
    held = by_command(FACT_ID, WORDS, status="quarantined", tainted=True)
    _facts(bench, held)
    assert isinstance(_start(bench, "fact", FACT_ID), dict)
    assert len(_saved(bench)) == 1
