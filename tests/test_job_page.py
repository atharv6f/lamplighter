"""What a job's run may do to the page the job keeps up to date."""

from collections.abc import Callable
from dataclasses import replace
from datetime import timedelta
from pathlib import Path

import pytest

from lamplighter.core import artifact_replies as replies
from lamplighter.core import job_run_spec
from lamplighter.core.artifact_looks import look_faults
from lamplighter.core.artifact_tabs import tabs_of
from lamplighter.core.page_rows import may_hold_rows
from lamplighter.ports import (
    RUN_STARTED,
    ArtifactEdit,
    ByLamplighter,
    ByRun,
    FilledColumn,
    JsonObject,
    NewEvent,
    SavedLookUp,
    ShapePart,
    TakeOutPart,
    ToolCallPart,
    WriteCells,
)
from tests.artifact_chat import plain_text
from tests.artifact_kit import ARTIFACT, YOU, change, done
from tests.dying_artifact_store import DiesOnce
from tests.job_life_kit import ends, says
from tests.job_page_kit import JobPage, deleted, make_call, one_call, squat
from tests.kill_kit import Killed
from tests.page_kit import LOG, SHEET_ID, add_a_tab
from tests.sqlite.helpers import run


@pytest.fixture
def page(tmp_path: Path) -> JobPage:
    return JobPage(tmp_path)


def by_hand(page: JobPage, *edits: ArtifactEdit) -> None:
    """Save edits of yours in the sheet, as you do in the app."""
    page.world.changes += 1
    made = change(*edits, change_id=f"yours-{page.world.changes}")
    done(run(page.world.store.save(replace(made, artifact_id=SHEET_ID))))


def correct(page: JobPage, place: int, name: str, value: float | str | None) -> None:
    """Type a value into a cell of the sheet."""
    cells = {page.column_id(name): value}
    by_hand(page, WriteCells(page.row_id(place), page.sheet_version(), cells))


def test_a_run_adds_rows_and_changes_the_ones_that_are_there(page: JobPage) -> None:
    newer: JsonObject = {"Day": "2026-01-12", "Exercise": "Squat", "Weight": 65}
    said = page.said(page.changing(page.add(squat(62), newer)))
    assert said.startswith("Saved"), said
    assert [(row["Day"], row["Weight"]) for row in page.rows() if "Weight" in row] == [
        ("2026-01-10", 62),
        ("2026-01-12", 65),
    ]


def test_a_run_changes_no_more_than_rows(page: JobPage) -> None:
    column = page.column_id("Weight")
    html = LOG.replace("What I lifted", "Lifts")
    asked = (
        page.changing({"do": "remove", "part": column}),
        page.changing(title="Lifts"),
        page.changing(look={"accent": "#112233"}),
        page.changing(
            {"do": "write", "part": page.world.now().parts[0].part_id, "text": html},
            artifact_id=ARTIFACT,
        ),
        page.changing(artifact_id=ARTIFACT, title="Lifts"),
    )
    before = (page.world.now(), page.world.now(SHEET_ID))
    for each in asked:
        assert page.said(each) == replies.refused(
            replies.ROWS_ONLY, replies.NOTHING_CHANGED
        )
    assert (page.world.now(), page.world.now(SHEET_ID)) == before


def test_a_run_hears_of_its_job_before_its_colors(page: JobPage) -> None:
    hard_to_read: JsonObject = {"page": "#111111", "text": "#121212"}
    for artifact_id in (SHEET_ID, ARTIFACT):
        said = page.said(page.changing(artifact_id=artifact_id, look=hard_to_read))
        assert said == replies.refused(replies.ROWS_ONLY, replies.NOTHING_CHANGED)


def test_a_change_of_rows_is_not_told_of_a_look_that_was_there(page: JobPage) -> None:
    wrong = "is hard to read"
    assert look_faults(page.world.now(SHEET_ID).look)
    in_a_run = page.said(page.changing(page.add(squat(62))))
    assert in_a_run.startswith("Saved") and wrong not in in_a_run
    row = page.run(ends(), says("Done."))
    page.ask(row, "It was 64.", page.changing(page.add(squat(64))))
    asked = plain_text(page.results(row)[-1])
    assert asked.startswith("Saved") and wrong not in asked


def test_a_run_puts_no_earlier_version_back(page: JobPage) -> None:
    correct(page, 0, "Weight", 70)
    asked = ToolCallPart(
        "c1", "change_artifact", {"id": SHEET_ID, "version": 2, "back_to": 1}
    )
    assert replies.ROWS_ONLY in page.said(asked)
    assert page.sheet_version() == 2


def test_what_you_ask_for_under_a_result_may_change_all_of_it(page: JobPage) -> None:
    row = page.run(ends(), says("Done."))
    correct(page, 0, "Weight", 70)
    asked = page.changing(page.add(squat(80)), title="Lifts")
    page.ask(row, "Call it Lifts, and it was 80.", asked)
    assert page.world.now(SHEET_ID).head.title == "Lifts"
    assert page.rows()[0]["Weight"] == 80


def test_what_you_typed_stays_and_the_run_is_told(page: JobPage) -> None:
    correct(page, 0, "Weight", 70)
    asked = page.changing(page.add({**squat(60.5), "Done": False}))
    (result,) = page.calls(asked)
    assert page.rows()[0]["Weight"] == 70
    assert page.rows()[0]["Done"] is False
    assert "70, where you would have put 60.5" in plain_text(result)
    fact = result["artifact"]
    assert isinstance(fact, dict)
    assert fact["kept_yours"] == [
        {
            "row": page.row_id(0),
            "column": page.column_id("Weight"),
            "yours": 70,
            "found": 60.5,
        }
    ]


def test_a_change_that_is_all_yours_is_no_refusal(page: JobPage) -> None:
    correct(page, 0, "Weight", 70)
    (result,) = page.calls(page.changing(page.add(squat(61))))
    assert result["is_error"] is False
    assert plain_text(result).startswith(replies.NOTHING_CHANGED)
    assert page.sheet_version() == 2


def test_a_change_that_found_no_words_is_told_beside_what_is_yours(
    page: JobPage,
) -> None:
    correct(page, 0, "Weight", 70)
    gone: JsonObject = {"do": "replace", "old": "Lunge", "new": "Lunges"}
    said = page.said(page.changing(page.add(squat(61)), gone))
    assert said.startswith(replies.NOTHING_CHANGED)
    assert "Lunge" in said and "70, where you would have put 61" in said


def test_a_row_whose_name_you_corrected_stays_one_row(page: JobPage) -> None:
    correct(page, 0, "Exercise", "Front squat")
    page.said(page.changing(page.add(squat(64))))
    assert [(row["Exercise"], row.get("Weight")) for row in page.rows()] == [
        ("Front squat", 64),
        ("Row", None),
    ]


def test_a_row_you_took_out_stays_out(page: JobPage) -> None:
    by_hand(page, TakeOutPart(page.row_id(0), 1))
    said = page.said(page.changing(page.add(squat(64))))
    assert "a row they took out, not added again" in said
    assert [row["Exercise"] for row in page.rows()] == ["Row"]


def test_the_first_page_a_run_makes_is_the_jobs_own(tmp_path: Path) -> None:
    page = JobPage(tmp_path, keeps=None)
    row = page.run(one_call(make_call()), ends(), says("Done."))
    made = page.results(row)[0]
    fact = made["artifact"]
    assert isinstance(fact, dict)
    assert replies.NOW_THE_JOBS in plain_text(made)
    assert page.job.keeps == fact["id"]
    page.said(make_call())
    assert page.job.keeps == fact["id"], "a second page took the place of the first"


def test_the_run_that_made_the_page_may_still_put_it_right(tmp_path: Path) -> None:
    page = JobPage(tmp_path, keeps=None)
    title = {"version": 1, "title": "Lifts"}

    def rename(text: str) -> ToolCallPart:
        made = text.split()[1].strip(",")
        return ToolCallPart("c1", "change_artifact", {"id": made, **title})

    row = page.run_in_turn(make_call(), rename)
    assert plain_text(page.results(row)[1]).startswith("Saved")
    assert page.world.now(str(page.job.keeps)).head.title == "Lifts"


def test_a_page_with_no_rows_is_not_kept(tmp_path: Path) -> None:
    page = JobPage(tmp_path, keeps=None)
    page.said(make_call("<h1>This week</h1>"))
    assert page.job.keeps is None


def test_a_run_is_told_what_its_job_keeps(page: JobPage) -> None:
    told = page.before(page.claim())
    assert told is not None
    assert f"keeps the page {ARTIFACT}" in told.said
    assert f"the sheet {SHEET_ID}" in told.said


def test_a_deleted_page_is_not_made_again(page: JobPage) -> None:
    deleted(page.world, ARTIFACT)
    told = page.before(page.claim())
    assert told is not None and "can't be opened" in told.said
    page.said(make_call())
    assert page.job.keeps == ARTIFACT


def test_the_page_a_run_made_is_saved_as_the_runs_change(tmp_path: Path) -> None:
    page = JobPage(tmp_path, keeps=None)
    row = page.run(one_call(make_call()), ends(), says("Done."))
    versions = run(page.world.library.versions(str(page.job.keeps)))
    assert isinstance(versions, tuple)
    by = versions[0].by
    assert isinstance(by, ByRun) and by.session_id == row.session_id
    assert by != YOU


def test_a_chat_puts_only_the_layout_of_a_kept_sheet_back(page: JobPage) -> None:
    row = page.run(ends(), says("Done."))
    column = page.world.now(SHEET_ID).parts[3]
    assert (column.kind, column.name) == ("column", "Weight")
    by_hand(page, ShapePart(column.part_id, 1, "Kilos", column.settings))
    correct(page, 0, "Kilos", 70)
    asked = ToolCallPart(
        "c1", "change_artifact", {"id": SHEET_ID, "version": 3, "back_to": 1}
    )
    page.ask(row, "Put it back as it was.", asked)
    said = plain_text(page.results(row)[-1])
    assert replies.LAYOUT_BACK.format(to=1) in said
    assert page.rows()[0]["Weight"] == 70


# --- a sheet or a page that you gave another tab

PRESS: JsonObject = {"Day": "2026-01-12", "Exercise": "Press", "Weight": 40}


def test_a_run_goes_on_with_a_sheet_that_got_a_tab(page: JobPage) -> None:
    correct(page, 0, "Weight", 70)
    add_a_tab(page.world)
    add_a_tab(page.world, ARTIFACT)
    said = page.said(page.changing(page.add(squat(61), PRESS)))
    assert "70, where you would have put 61" in said
    assert [(r["Exercise"], r.get("Weight")) for r in page.rows()] == [
        ("Squat", 70),
        ("Row", None),
        ("Press", 40),
    ]


def test_a_run_adds_no_tab_and_writes_in_no_other(page: JobPage) -> None:
    add_a_tab(page.world)
    notes = page.world.now(SHEET_ID).parts[-1]
    assert notes.kind == "tab"
    before = page.world.now(SHEET_ID)
    for asked in (
        {"do": "add_tab", "type": "document", "name": "More", "text": "Plums"},
        {"do": "add", "after": notes.part_id, "text": "Plums"},
        {"do": "remove", "part": notes.part_id},
    ):
        assert replies.ROWS_ONLY in page.said(page.changing(asked))
    assert page.world.now(SHEET_ID) == before


def test_the_rows_stay_when_the_tab_is_put_back_out(page: JobPage) -> None:
    add_a_tab(page.world)
    page.said(page.changing(page.add(PRESS)))
    row = page.run(ends(), says("Done."))
    asked = ToolCallPart(
        "c1", "change_artifact", {"id": SHEET_ID, "version": 3, "back_to": 1}
    )
    page.ask(row, "Put it back as it was.", asked)
    assert replies.LAYOUT_BACK.format(to=1) in plain_text(page.results(row)[-1])
    assert [r["Exercise"] for r in page.rows()] == ["Squat", "Row", "Press"]
    assert not tabs_of(page.world.now(SHEET_ID))


def test_a_row_left_as_yours_is_not_said_to_be_taken_out(page: JobPage) -> None:
    correct(page, 0, "Weight", 70)
    out = ({"do": "remove", "part": page.row_id(n)} for n in (0, 1))
    said = page.said(page.changing(*out))
    assert "not taken out" in said and [r["Weight"] for r in page.rows()] == [70]
    assert said.count("- row: ") == 1, said


# --- a kill between the save and its result


def killed_in(page: JobPage, asked: ToolCallPart, meanwhile: Callable[[], None]) -> str:
    """Kill the service as the call has saved, start again, and give its result."""
    parts = page.loop.artifacts
    assert parts is not None
    page.loop.artifacts = replace(parts, store=DiesOnce(parts.store))
    row = page.claim()
    with pytest.raises(Killed):
        page.carry_on(row, one_call(asked))
    meanwhile()
    page.loop.running.end(row.session_id or "")
    page.turn(row, job_run_spec(page.spec), ends(), says("Done."))
    return plain_text(page.results(row)[0])


def test_what_was_yours_before_a_kill_is_told_the_same_after(page: JobPage) -> None:
    correct(page, 0, "Weight", 70)
    asked = page.changing(page.add({**squat(61), "Done": False}))
    said = killed_in(page, asked, lambda: correct(page, 0, "Weight", 71))
    assert said.startswith("Saved"), said
    assert "70, where you would have put 61" in said
    assert page.rows()[0]["Weight"] == 71


def test_a_page_made_before_a_kill_becomes_the_jobs_after_it(tmp_path: Path) -> None:
    page = JobPage(tmp_path, keeps=None)
    said = killed_in(page, make_call(), lambda: None)
    assert replies.NOW_THE_JOBS in said
    assert page.job.keeps is not None


# A job on a model on this Mac: what it writes stays here, and its page with it.


@pytest.fixture
def here(tmp_path: Path) -> JobPage:
    """A job that is kept on this Mac, with a page and a sheet that aren't."""
    return JobPage(tmp_path, kept_here=True)


def kept_here(page: JobPage) -> tuple[bool, bool]:
    """Say of the page and of its sheet whether they are kept on this Mac."""
    return page.world.now().head.kept_here, page.world.now(SHEET_ID).head.kept_here


def send_out(page: JobPage) -> None:
    """Give the job a model elsewhere, with your yes to what it holds till now."""
    page.change(kept_here=False, sent_out_at=page.world.now(SHEET_ID).head.changed_at)
    page.world.clock.wall += timedelta(minutes=1)


def test_a_page_is_kept_here_with_the_first_row_written_here(here: JobPage) -> None:
    assert kept_here(here) == (False, False)
    assert here.said(here.changing(here.add(squat(62)))).startswith("Saved")
    assert kept_here(here) == (True, True)
    assert here.world.now().version == 1, "the page itself didn't change"
    head = here.world.now().head
    assert may_hold_rows(head, here.world.now(SHEET_ID)), "it stands empty"


def test_a_job_sent_out_goes_on_with_its_page(here: JobPage) -> None:
    here.said(here.changing(here.add(squat(62))))
    send_out(here)
    told = here.before(here.claim())
    assert told is not None and f"keeps the page {ARTIFACT}" in told.said
    for weight in (64, 66):
        said = here.said(here.changing(here.add(squat(weight))))
        assert said.startswith("Saved"), said
    assert kept_here(here) == (True, True)


def test_a_job_with_no_yes_of_yours_can_t_open_a_page_kept_here(here: JobPage) -> None:
    here.said(here.changing(here.add(squat(62))))
    here.change(kept_here=False)
    told = here.before(here.claim())
    assert told is not None and "can't be opened" in told.said
    assert SHEET_ID not in told.said
    said = here.said(here.changing(here.add(squat(64))))
    assert replies.NO_SUCH.format(id=SHEET_ID) in said


@pytest.mark.parametrize("deleted_since", [False, True])
def test_what_a_chat_here_wrote_after_your_yes_closes_the_page(
    here: JobPage, deleted_since: bool
) -> None:
    here.said(here.changing(here.add(squat(62))))
    send_out(here)
    chat = "sess-kept-chat"
    if not deleted_since:
        started = NewEvent(
            RUN_STARTED, 1, {"kept_here": True}, here.now(), run_id="run-1"
        )
        assert run(here.loop.log.append(chat, (started,), 0)) == 1
    made = change(change_id="kept-chat")
    column = here.column_id("Weight")
    cells = WriteCells(here.row_id(0), here.sheet_version(), {column: 71})
    asked = replace(
        made,
        artifact_id=SHEET_ID,
        edits=(cells,),
        by=ByRun(chat, "run-1"),
        asker="kept_run",
    )
    done(run(here.world.store.save(asked)))
    said = here.said(here.changing(here.add(squat(64))))
    assert replies.NO_SUCH.format(id=SHEET_ID) in said


@pytest.mark.parametrize("only_here", [False, True])
def test_a_job_sent_out_goes_on_after_update_now(
    here: JobPage, only_here: bool
) -> None:
    here.said(here.changing(here.add(squat(62))))
    send_out(here)
    column = here.column_id("Weight")
    looked_up = SavedLookUp(
        table=here.world.now(SHEET_ID).parts[0].part_id,
        tool="gym__list_sessions",
        arguments={},
        rows_at="sessions",
        columns=(FilledColumn(column, "kilos"),),
        takes_out_rest=False,
        session_id="s-monday",
        looked_at=here.now(),
        only_here=only_here,
    )
    pressed = replace(
        change(change_id="press"),
        artifact_id=SHEET_ID,
        edits=(WriteCells(here.row_id(0), here.sheet_version(), {column: 71}),),
        by=ByLamplighter(),
        asker="kept_run",
        look_ups=(looked_up,),
    )
    done(run(here.world.store.save(pressed)))
    said = here.said(here.changing(here.add(squat(64))))
    assert (replies.NO_SUCH.format(id=SHEET_ID) in said) == only_here
