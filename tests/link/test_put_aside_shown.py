"""How the app is shown a job's run that put something aside for your yes."""

import asyncio
import dataclasses
from pathlib import Path

import pytest

from lamplighter.app.link.run_attention import runs_to_look_at
from lamplighter.core.event_types import RUN_SEEN
from lamplighter.core.link import Outside, SessionFold, fold, new_fold
from lamplighter.core.link.run_attention import run_entries
from lamplighter.core.put_aside import FOLLOW_UP
from lamplighter.ports import Failure, OccurrenceRow
from lamplighter.ports import owner_records as records
from tests.job_life_kit import ends, says
from tests.link.test_job_attention import link_context
from tests.question_kit import asks, put
from tests.test_put_aside import Aside

OF_THE_JOB = Outside(job=records.JobName(job="venue", kept_here=False, rehearsal=False))


@pytest.fixture
def job() -> Aside:
    return Aside()


def unfinished(job: Aside) -> OccurrenceRow:
    """Run the job, which puts one change aside and says it could not finish."""
    said = ends("No venue is free", ending="could_not_finish")
    return job.run(asks(put("milk", "one")), said, says("It waits for your yes."))


def folded(job: Aside, row: OccurrenceRow) -> tuple[SessionFold, list[records.Change]]:
    made = new_fold(row.session_id or "", OF_THE_JOB)
    items: list[records.Change] = []
    for event in job.events(row):
        step = fold(made, event)
        made = step.fold
        items += step.changes
    return made, items


def shown(changes: list[records.Change]) -> list[object]:
    return [each.item for each in changes if isinstance(each, records.ItemChange)]


def kinds(job: Aside, *folds: SessionFold) -> list[tuple[str, str | None]]:
    entries = run_entries(folds, job.clock.now(), [job.job])
    return [(entry.kind, entry.run) for entry in entries]


def test_the_job_s_run_is_listed_still_while_its_follow_up_is_the_newest(
    job: Aside,
) -> None:
    row = unfinished(job)
    before, _ = folded(job, row)
    listed = kinds(job, before)
    assert [kind for kind, _run in listed] == ["unfinished_run"]
    job.follow(row)
    assert kinds(job, folded(job, row)[0]) == listed
    job.says_yes(row, says("Milk is noted."))
    after, _ = folded(job, row)
    assert after.run is not None and after.run.trigger == FOLLOW_UP
    assert kinds(job, after) == listed


def test_the_job_s_run_marked_seen_is_listed_no_more(job: Aside) -> None:
    row = unfinished(job)
    job.follow(row)
    job.says_yes(row, says("Milk is noted."))
    made, _ = folded(job, row)
    assert made.job_run is not None
    seen = dataclasses.replace(
        job.events(row)[-1],
        session_id=made.side_log,
        v=1,
        type=RUN_SEEN,
        payload={"session": row.session_id, "runs": [made.job_run.id]},
        run_id=None,
        seq=len(job.events(row)) + 1,
    )
    assert kinds(job, fold(made, seen).fold) == []


def test_a_follow_up_that_failed_is_the_one_listed(job: Aside) -> None:
    row = unfinished(job)
    job.follow(row)
    made, _ = folded(job, row)
    assert made.run is not None
    ended = dataclasses.replace(
        made, run=dataclasses.replace(made.run, reason="failed", ended_at=job.now())
    )
    assert kinds(job, ended) == [("failed_run", made.run.id)]


def test_what_starts_a_follow_up_is_no_message_of_yours(job: Aside) -> None:
    row = unfinished(job)
    job.follow(row)
    _, items = folded(job, row)
    messages = [each for each in shown(items) if isinstance(each, records.MessageItem)]
    texts = [each.text.text for each in messages]
    assert not [text for text in texts if "your reply is out" in text]


def test_the_put_aside_call_is_shown_as_not_made(job: Aside) -> None:
    row = unfinished(job)
    _, items = folded(job, row)
    steps = [each for each in shown(items) if isinstance(each, records.StepItem)]
    assert "skipped" in {step.state for step in steps}
    assert "failed" not in {step.state for step in steps}


def test_the_list_from_the_store_holds_the_job_s_run(
    job: Aside, tmp_path: Path
) -> None:
    row = unfinished(job)
    job.follow(row)
    found = asyncio.run(runs_to_look_at(link_context(job, tmp_path)))
    assert not isinstance(found, Failure), found
    assert [entry.kind for entry in found] == ["unfinished_run"]
