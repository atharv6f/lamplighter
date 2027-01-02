"""You delete a job with the page it keeps up to date, and bring both back."""

import dataclasses
from pathlib import Path

import pytest

from lamplighter.adapters.in_memory import InMemoryRolloutLedger
from lamplighter.adapters.sqlite import (
    SqliteChangeStore,
    SqliteJobLedger,
    SqliteJobStore,
)
from lamplighter.app.kept_things import KeptThings
from lamplighter.app.link import ACTS, ActRunner, JobsParts, OwnParts
from lamplighter.app.link.job_delete import ANOTHERS_PAGE
from lamplighter.core.link import LEVELS
from lamplighter.ports import (
    ActChange,
    ByYou,
    Failure,
    JobPut,
    SavedAct,
    ThingName,
    utc_text,
)
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import JobRemoveParams
from tests.artifact_kit import ARTIFACT
from tests.link.test_deleted import (
    CLIENT,
    artifact,
    bring_back,
    changes_of,
    done,
    empty,
    titles,
)
from tests.link.test_manage_sessions import Bench, chats_bench, run
from tests.saved_jobs_kit import jobs_on
from tests.schedule_kit import NO_REPOS, job
from tests.watch_kit import NoFindings

NOTES = dataclasses.replace(job("notes"), name="My notes", keeps=ARTIFACT)
BOTH = {("job", "My notes"), ("artifact", "Picnic plan")}


def with_jobs(bench: Bench, folder: Path) -> Bench:
    """Give the bench the parts of the jobs beside its own."""
    jobs = JobsParts(
        SqliteJobLedger(bench.connection),
        SqliteJobStore(bench.connection),
        folder,
        NO_REPOS,
        InMemoryRolloutLedger(),
        SqliteChangeStore(bench.connection),
        findings=NoFindings(),
    )
    kept = bench.context.own.get(KeptThings)
    bench.context = dataclasses.replace(bench.context, own=OwnParts([jobs, kept]))
    bench.runner = ActRunner(bench.context, bench.runner_parts, ACTS, LEVELS)
    return bench


@pytest.fixture
def bench(tmp_path: Path) -> Bench:
    made = with_jobs(chats_bench(tmp_path), tmp_path)
    artifact(made)
    save(made, NOTES.id)
    return made


def save(bench: Bench, job_id: str) -> None:
    """Save a job of this id that keeps the page."""
    put = JobPut(dataclasses.replace(NOTES, id=job_id), None, ByYou(CLIENT))
    act = SavedAct(
        f"req-{job_id}", "job.save", "a" * 64, {}, utc_text(bench.clock.now())
    )
    saved = run(bench.runner_parts.acts.save(act, ActChange(put_job=put)))
    assert not isinstance(saved, Failure), saved


def delete(bench: Bench, with_page: bool | None, request: str = "") -> object:
    params = JobRemoveParams(
        job="notes", with_page=with_page, request_id=request or bench.request()
    )
    return bench.act("job.remove", params)


@pytest.mark.parametrize("with_page", [None, False])
def test_the_page_stays_unless_you_say_so(bench: Bench, with_page: bool | None) -> None:
    done(delete(bench, with_page), bench)
    assert titles(bench) == [("job", "My notes")]
    done(bring_back(bench, "job", "notes"), bench)
    assert jobs_on(bench.connection) == (NOTES,)


def test_the_page_goes_with_its_job_and_comes_back_with_it(bench: Bench) -> None:
    library = bench.context.own.get(KeptThings).artifacts.library
    before = run(library.get(ARTIFACT))
    request = bench.request()
    first = delete(bench, True, request)
    done(first, bench)
    assert set(titles(bench)) == BOTH
    changes = changes_of(bench, ThingName("job", "notes"))
    assert changes[-1].by == ByYou(CLIENT)
    # A repeat of the press changes nothing more.
    assert delete(bench, True, request) == first
    done(bring_back(bench, "job", "notes"), bench)
    assert titles(bench) == []
    assert run(library.get(ARTIFACT)) == before
    assert jobs_on(bench.connection) == (NOTES,)
    # And now it stays, whatever is sent again.
    delete(bench, True, request)
    assert titles(bench) == []


def test_a_kill_before_the_page_goes_is_made_up_for(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = bench.context.own.get(KeptThings).artifacts.store

    async def killed(*asked: object) -> None:
        raise KeyboardInterrupt

    request = bench.request()
    with monkeypatch.context() as patch:
        patch.setattr(store, "delete", killed)
        with pytest.raises(KeyboardInterrupt):
            delete(bench, True, request)
    assert titles(bench) == [("job", "My notes")]
    delete(bench, True, request)
    assert set(titles(bench)) == BOTH


def test_a_page_that_can_not_go_is_said_to_stay(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = bench.context.own.get(KeptThings).artifacts.store

    async def down(*asked: object) -> Failure:
        return Failure("unavailable", "none", "No drive.", "test")

    monkeypatch.setattr(store, "delete", down)
    found = delete(bench, True)
    assert isinstance(found, dict) and found["page_stays"] is True
    assert titles(bench) == [("job", "My notes")]


def test_a_page_another_job_keeps_stays_with_both(bench: Bench) -> None:
    save(bench, "others")
    refused = delete(bench, True)
    assert isinstance(refused, Refusal)
    assert (refused.reason, refused.message.text) == (
        "bad_job",
        ANOTHERS_PAGE.format("My notes"),
    )
    assert titles(bench) == []
    done(delete(bench, False), bench)


def test_a_job_comes_back_without_a_page_that_was_emptied(bench: Bench) -> None:
    done(delete(bench, True), bench)
    kept = bench.context.own.get(KeptThings).artifacts.store
    assert run(kept.empty(ARTIFACT, ByYou(CLIENT))) is None
    done(bring_back(bench, "job", "notes"), bench)
    assert jobs_on(bench.connection) == (NOTES,)


def test_emptying_takes_both(bench: Bench) -> None:
    done(delete(bench, True), bench)
    done(empty(bench), bench)
    assert titles(bench) == []
