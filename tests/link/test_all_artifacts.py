"""The list behind the page of everything made: what is there, whose, and in order."""

import dataclasses
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest

from lamplighter.adapters.in_memory import InMemoryRolloutLedger
from lamplighter.adapters.sqlite import (
    SqliteArtifactLibrary,
    SqliteArtifactStore,
    SqliteJobLedger,
    SqliteJobStore,
)
from lamplighter.app.link.all_artifacts import artifact_all
from lamplighter.app.link.artifacts import ArtifactParts
from lamplighter.app.link.chat_links import ChatLinkParts
from lamplighter.app.link.jobs import job_get
from lamplighter.app.link.jobs_parts import JobsParts
from lamplighter.app.link.own_parts import OwnParts
from lamplighter.core import Things
from lamplighter.core.occurrence_facts import facts_of
from lamplighter.ports import (
    ByRun,
    Failure,
    SetTitle,
)
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import (
    ArtifactAllParams,
    ArtifactAllReturns,
    ArtifactJob,
    JobGetParams,
    JobGetReturns,
    ListedArtifact,
)
from tests.artifact_kit import ARTIFACT, YOU, change, new, text
from tests.job_life_kit import VENUE
from tests.link.chat_kit import ChatBench, chat_bench, run
from tests.link.linked_kit import answered, link_bench, set_up
from tests.no_changes import NoChanges
from tests.page_kit import SHEET_ID, make_page, make_sheet
from tests.watch_kit import NoFindings

HERE = "sess-here"
AT = "2026-12-01T09:00:00.000Z"


@pytest.fixture
def bench(tmp_path: Path) -> Iterator[ChatBench]:
    """A chat, and nothing made yet."""
    made = link_bench(chat_bench(tmp_path))
    own, connection = made.context.own, made.connection
    jobs = JobsParts(
        SqliteJobLedger(connection),
        SqliteJobStore(connection),
        tmp_path,
        None,
        InMemoryRolloutLedger(),
        NoChanges(),
        NoFindings(),
    )
    parts = [own.get(ChatLinkParts), own.get(Things), jobs]
    library = SqliteArtifactLibrary(connection)
    made.context = dataclasses.replace(
        made.context, own=OwnParts([*parts, ArtifactParts(library)])
    )
    answered(made, HERE, "Write it down", "Done.")
    yield made
    made.connection.close()


def store(bench: ChatBench) -> SqliteArtifactStore:
    return SqliteArtifactStore(bench.connection, bench.clock, 1_000_000)


def named(number: int) -> str:
    return f"a-{number:012x}"


def make(bench: ChatBench, number: int, title: str, chat: str = HERE) -> str:
    """Make a document in a chat, a minute after the last one."""
    run(bench.clock.sleep(60))
    asked = new(text(number, f"Words of {title}."), artifact_id=named(number))
    asked = dataclasses.replace(asked, title=title, by=ByRun(chat, "run-1"))
    assert not isinstance(run(store(bench).make(asked)), Failure)
    return named(number)


def all_of(bench: ChatBench, **asked: object) -> ArtifactAllReturns:
    params = ArtifactAllParams(**asked)  # type: ignore[arg-type]
    found = run(artifact_all(bench.context, params))
    assert isinstance(found, ArtifactAllReturns), found
    return found


def listed(bench: ChatBench, **asked: object) -> tuple[ListedArtifact, ...]:
    return all_of(bench, **asked).artifacts


def titles(bench: ChatBench, **asked: object) -> list[str]:
    return [each.artifact.title for each in listed(bench, **asked)]


def test_the_newest_change_comes_first(bench: ChatBench) -> None:
    assert listed(bench) == ()
    first = make(bench, 1, "Boiler")
    make(bench, 2, "Lisbon")
    assert titles(bench) == ["Lisbon", "Boiler"]
    run(bench.clock.sleep(60))
    renamed = dataclasses.replace(
        change(SetTitle("Boiler", "The boiler")), artifact_id=first
    )
    assert not isinstance(run(store(bench).save(renamed)), Failure)
    (top, _) = listed(bench)
    assert (top.artifact.title, top.session, top.job) == ("The boiler", HERE, None)


def test_a_deleted_one_is_not_listed(bench: ChatBench) -> None:
    gone = make(bench, 1, "Boiler")
    rev = all_of(bench).rev
    assert run(store(bench).delete(gone, YOU, "you")) is None
    assert titles(bench) == []
    assert all_of(bench).rev != rev


def test_one_outlives_its_chat(bench: ChatBench) -> None:
    make(bench, 1, "Boiler")
    bench.deleted(HERE)
    (left,) = listed(bench)
    assert (left.artifact.title, left.session) == ("Boiler", None)


def test_only_one_type_is_given_when_asked(bench: ChatBench) -> None:
    make(bench, 1, "Boiler")
    make_sheet(store(bench))
    assert titles(bench, type="sheet") == ["Training"]
    assert titles(bench, type="slides") == []


def test_a_search_gives_the_words_beside_what_it_found(bench: ChatBench) -> None:
    make(bench, 1, "Boiler")
    make(bench, 2, "Lisbon")
    (by_title,) = listed(bench, words="boil")
    (by_words,) = listed(bench, words="words lisb")
    assert (by_title.artifact.title, by_title.line) == ("Boiler", None)
    assert by_words.line is not None and "Words of Lisbon" in by_words.line.text
    assert len(listed(bench, words="  ")) == 2


@pytest.mark.parametrize(("outside", "source"), [(True, "outside"), (False, "model")])
def test_words_from_outside_are_marked_so(
    bench: ChatBench, outside: bool, source: str
) -> None:
    make_sheet(store(bench), outside=outside)
    (found,) = listed(bench, words="squat")
    assert found.line is not None and found.line.source == source


def test_a_job_that_keeps_a_page_is_named_with_the_page_and_its_sheet(
    bench: ChatBench,
) -> None:
    make_sheet(store(bench))
    make_page(store(bench), bench.context.own.get(ArtifactParts).library)
    set_up(bench, dataclasses.replace(VENUE, keeps=ARTIFACT), AT)
    job = ArtifactJob(id="venue", name="Venue", keeps=True)
    assert {each.artifact.id: each.job for each in listed(bench)} == {
        ARTIFACT: job,
        SHEET_ID: job,
    }


def test_a_job_gives_what_it_keeps_while_that_is_there(bench: ChatBench) -> None:
    def kept(job: str) -> ListedArtifact | None:
        found = run(job_get(bench.context, JobGetParams(job=job)))
        assert isinstance(found, JobGetReturns), found
        return found.kept

    make_sheet(store(bench))
    make_page(store(bench), bench.context.own.get(ArtifactParts).library)
    set_up(bench, VENUE, AT)
    set_up(bench, dataclasses.replace(VENUE, id="log", keeps=ARTIFACT), AT)
    (in_the_list,) = [e for e in listed(bench) if e.artifact.id == ARTIFACT]
    assert (kept("venue"), kept("log")) == (None, in_the_list)
    # A page whose sheet you deleted is still there, and says so itself.
    assert run(store(bench).delete(SHEET_ID, YOU, "you")) is None
    assert kept("log") == in_the_list
    assert run(store(bench).delete(ARTIFACT, YOU, "you")) is None
    assert kept("log") is None


def test_what_a_run_made_is_its_jobs(bench: ChatBench) -> None:
    set_up(bench, VENUE, AT)
    due = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
    row = facts_of(VENUE, {}, due).claimed(due, "on_time")
    ledger = bench.context.own.get(JobsParts).ledger
    assert run(ledger.record_tick((row,), {}, ())) is None
    assert row.session_id is not None
    bench.started(row.session_id)
    make(bench, 1, "Venues", row.session_id)
    (found,) = listed(bench)
    assert found.job == ArtifactJob(id="venue", name="Venue", keeps=False)
    assert found.session == row.session_id


def test_a_long_list_comes_a_page_at_a_time(bench: ChatBench) -> None:
    for number in range(1, 4):
        make(bench, number, f"Note {number}")
    first = all_of(bench, limit=2)
    assert [each.artifact.title for each in first.artifacts] == ["Note 3", "Note 2"]
    assert first.next is not None
    rest = all_of(bench, limit=2, cursor=first.next)
    assert [each.artifact.title for each in rest.artifacts] == ["Note 1"]
    assert rest.next is None
    # The list grew shorter since its first page was read.
    assert run(store(bench).delete(named(1), YOU, "you")) is None
    past = all_of(bench, limit=2, cursor=first.next)
    assert (past.artifacts, past.next) == ((), None)


@pytest.mark.parametrize(
    "asked",
    [
        {"limit": 0},
        {"cursor": "-1"},
        {"cursor": "\u00b2"},
        {"cursor": "1" * 5_000},
        {"words": "a" * 257},
    ],
)
def test_a_wrong_ask_is_refused(bench: ChatBench, asked: dict[str, object]) -> None:
    params = ArtifactAllParams(**asked)  # type: ignore[arg-type]
    found = run(artifact_all(bench.context, params))
    assert isinstance(found, Refusal) and found.reason == "bad_request"
