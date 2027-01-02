"""You start a chat on what is open: a job or a saved fact."""

from dataclasses import replace
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from lamplighter.adapters.in_memory import InMemoryRolloutLedger
from lamplighter.adapters.sqlite import (
    SqliteChangeStore,
    SqliteDeletedStore,
    SqliteJobLedger,
)
from lamplighter.app.link import ACTS, JobsParts, OwnParts
from lamplighter.app.link.about_open import GOES_OUT
from lamplighter.app.link.configs import VersionStores
from lamplighter.app.link.wire_memory import MemoryParts
from lamplighter.app.link.wire_models import ModelsParts
from lamplighter.app.readers import FactReader, JobReader
from lamplighter.core.user_message import shown_text, user_message_payload
from lamplighter.ports import (
    AboutThing,
    Failure,
    Inbound,
    MemoryItem,
    MemoryStatus,
    ScheduledJob,
)
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import Refusal
from tests.link.chat_kit import CLIENT, ChatBench, chat_bench, local_first, run
from tests.link.memory_link import memory_bench
from tests.memory_kit import by_command
from tests.saved_jobs_kit import store_of
from tests.schedule_kit import NO_REPOS, job
from tests.things_kit import things_with
from tests.watch_kit import NoFindings

NOTES = job("notes", every_minutes=60)
FACT_ID = "m-0123456789ab"
WORDS = "The made-up shop closes at six."


def _with(bench: ChatBench, *parts: object) -> None:
    own = OwnParts(
        [
            bench.parts,
            bench.context.own.get(VersionStores),
            bench.context.own.get(ModelsParts),
            *parts,
        ]
    )
    bench.context = replace(bench.context, own=own)


def _jobs(bench: ChatBench, *jobs: ScheduledJob) -> None:
    ledger = SqliteJobLedger(bench.connection)
    saved = store_of(*jobs)
    reader = JobReader(
        saved,
        SqliteDeletedStore(bench.connection),
        ledger,
        SqliteChangeStore(bench.connection),
    )
    parts = JobsParts(
        ledger,
        saved,
        Path(),
        NO_REPOS,
        InMemoryRolloutLedger(),
        SqliteChangeStore(bench.connection),
        NoFindings(),
    )
    _with(bench, parts, things_with({"job": reader}))


def _facts(bench: ChatBench, *items: MemoryItem) -> None:
    memory = memory_bench(*items).context.own.get(MemoryParts)
    _with(bench, memory, things_with({"fact": FactReader(memory.store)}))


def _start(
    bench: ChatBench, kind: records.AboutKind, thing_id: str, **more: Any
) -> object:
    about = records.OpenThing(about_kind=kind, id=thing_id)
    params = records.SessionStartParams(
        text="Why this?", about=about, request_id="req-1", **more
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
    assert (row.about, row.kept_here) == (AboutThing("job", "notes"), False)


def test_a_chat_on_a_job_kept_here_needs_your_yes_to_go_elsewhere(
    bench: ChatBench,
) -> None:
    _jobs(bench, replace(NOTES, kept_here=True))
    found = _start(bench, "job", "notes")
    assert isinstance(found, Refusal), found
    assert (found.reason, found.message.text) == ("goes_out", GOES_OUT)
    assert _saved(bench) == []
    assert isinstance(_start(bench, "job", "notes", send_out=True), dict)
    (row,) = _saved(bench)
    # The yes is for the job as it is now, and does not keep the chat here.
    assert row.about is not None and row.about.sent_out is not None
    assert not row.kept_here


def test_a_chat_on_this_mac_s_model_is_asked_nothing(bench: ChatBench) -> None:
    _facts(bench, by_command(FACT_ID, WORDS, kept_here=True))
    local_first(bench)
    assert isinstance(_start(bench, "fact", FACT_ID), dict)
    (row,) = _saved(bench)
    assert row.about == AboutThing("fact", FACT_ID, words=WORDS)
    assert row.kept_here


@pytest.mark.parametrize("tainted", [False, True])
def test_a_chat_on_a_fact_holds_its_words_from_the_store(
    bench: ChatBench, tainted: bool
) -> None:
    _facts(bench, by_command(FACT_ID, WORDS, tainted=tainted))
    assert isinstance(_start(bench, "fact", FACT_ID), dict)
    (row,) = _saved(bench)
    assert row.about == AboutThing("fact", FACT_ID, words=WORDS, outside=tainted)
    assert not row.kept_here


def test_a_fact_kept_here_goes_elsewhere_only_by_your_yes(bench: ChatBench) -> None:
    _facts(bench, by_command(FACT_ID, WORDS, kept_here=True))
    found = _start(bench, "fact", FACT_ID)
    assert isinstance(found, Refusal) and found.reason == "goes_out", found
    assert WORDS not in found.message.text
    assert isinstance(_start(bench, "fact", FACT_ID, send_out=True), dict)
    (row,) = _saved(bench)
    assert row.about is not None
    assert row.about.words == WORDS and row.about.sent_out is not None


def test_your_yes_for_a_thing_that_needs_none_is_not_saved(bench: ChatBench) -> None:
    _facts(bench, by_command(FACT_ID, WORDS))
    assert isinstance(_start(bench, "fact", FACT_ID, send_out=True), dict)
    (row,) = _saved(bench)
    assert row.about is not None and row.about.sent_out is None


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


def test_a_message_from_a_page_s_box_names_the_page(bench: ChatBench) -> None:
    assert isinstance(_start(bench, "page", "connections"), dict)
    (row,) = _saved(bench)
    assert row.about == AboutThing("page", "connections")
    shown = shown_text(user_message_payload(row, ZoneInfo("UTC")))
    assert "the box on Lamplighter's page Connections" in shown


def test_a_page_with_no_box_is_refused(bench: ChatBench) -> None:
    found = _start(bench, "page", "the moon")
    assert isinstance(found, Refusal) and found.reason == "bad_request"
    assert _saved(bench) == []
