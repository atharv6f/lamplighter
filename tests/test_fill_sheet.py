"""A job's run fills its sheet with what an account gave, and the look-up is kept."""

import dataclasses
from collections.abc import Callable
from pathlib import Path

import pytest

from lamplighter.core import artifact_replies as replies
from lamplighter.core import artifact_run_spec, artifact_tools, fill_sheet, job_run_spec
from lamplighter.core.artifact_changes import Edited
from lamplighter.core.artifact_tools import artifact_entries, job_artifact_entries
from lamplighter.core.left_as_yours import KeptYours
from lamplighter.core.rehearsals import rehearsal_tools
from lamplighter.core.sheet_filling import Filled
from lamplighter.ports import SavedLookUp, ToolCallPart, WriteCells
from tests.artifact_chat import plain_text
from tests.artifact_kit import ARTIFACT, change, done
from tests.job_page_kit import JobPage
from tests.look_up_kit import (
    ASKED,
    COLUMNS,
    FIND,
    GYM_SET,
    MadeUpGym,
    answer,
    fills,
    looks,
    session,
)
from tests.page_kit import SHEET_ID, SHEETS
from tests.run_history import SPEC
from tests.sqlite.helpers import run

SQUAT = session("2026-01-10", "Squat", 62)
PRESS = session("2026-01-12", "Press", 40)


class Gym(JobPage):
    """The job with the training log, and the made-up account."""

    def __init__(self, folder: Path) -> None:
        self.gym = MadeUpGym(answer(SQUAT, PRESS))
        super().__init__(folder, tools=lambda _clock: self.gym)
        # A job's run starts with the tools it names.
        self.spec = dataclasses.replace(
            SPEC, connector_sets=(GYM_SET,), preloaded_sets=("gym",)
        )

    def told(self, *asked: ToolCallPart) -> str:
        """Run the next day with these calls, and give what the last one answers."""
        return plain_text(self.calls(*asked)[-1])

    def look_ups(self) -> tuple[SavedLookUp, ...]:
        found = run(self.world.library.look_ups(SHEET_ID))
        assert isinstance(found, tuple), found
        return found

    def log(self) -> list[tuple[object, object, object]]:
        return [(r["Day"], r["Exercise"], r.get("Weight")) for r in self.rows()]


@pytest.fixture
def gym(tmp_path: Path) -> Gym:
    return Gym(tmp_path)


def test_the_rows_come_from_the_answer_and_the_look_up_is_kept(gym: Gym) -> None:
    told = gym.told(looks(), fills())
    assert told.startswith("Saved"), told
    assert "Rows in the answer: 2." in told
    assert gym.log() == [
        ("2026-01-10", "Squat", 62),
        ("2026-01-10", "Row", None),
        ("2026-01-12", "Press", 40),
    ]
    (kept,) = gym.look_ups()
    assert (kept.tool, kept.arguments, kept.rows_at) == (FIND, ASKED, "sessions")
    assert [each.found_at for each in kept.columns] == [
        each["found_at"] for each in COLUMNS
    ]
    assert not kept.takes_out_rest
    assert gym.world.now(SHEET_ID).head.outside


def test_a_thing_with_no_key_is_told_of_only_when_there_is_one(gym: Gym) -> None:
    done = Filled(Edited(gym.world.now(SHEET_ID), ()), rows=2, without_key=0)
    assert replies.filled_text(done) == "Rows in the answer: 2."
    left_out = replies.filled_text(dataclasses.replace(done, without_key=3))
    assert " 3 more had nothing in the key columns" in left_out


def test_only_so_much_of_yours_is_named() -> None:
    yours = [KeptYours(f"p-{n}", "Weight", n, 0) for n in range(41)]
    assert "more" not in replies.kept_yours_text(yours[:40])
    told = replies.kept_yours_text(yours).splitlines()
    assert told[-2:] == [
        "- p-39, Weight: 39, where you would have put 0",
        "- and 1 more.",
    ]


def test_a_changed_word_of_the_tool_ends_only_the_runs_that_have_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def ids() -> tuple[str, str]:
        chat = artifact_run_spec(SPEC, {"sheet": SHEETS})
        job = artifact_run_spec(job_run_spec(SPEC), {"sheet": SHEETS})
        return chat.config_id, job.config_id

    chat, job = ids()
    other = dataclasses.replace(fill_sheet.SPEC, description="Other words.")
    monkeypatch.setattr(artifact_tools, "FILL_SPEC", other)
    assert ids()[0] == chat
    assert ids()[1] != job


def test_the_look_up_is_kept_when_nothing_is_new(gym: Gym) -> None:
    gym.told(looks(), fills())
    version, before = gym.sheet_version(), gym.look_ups()
    result = gym.calls(looks(), fills())[-1]
    assert "refused" not in result and result["is_error"] is False
    assert "It already says that." in plain_text(result)
    assert gym.sheet_version() == version
    (kept,) = gym.look_ups()
    assert kept.looked_at > before[0].looked_at
    assert kept.session_id != before[0].session_id


def test_two_look_ups_of_a_run_are_both_kept(gym: Gym) -> None:
    gym.told(looks(), fills(), looks({"week": 4}), fills())
    assert [each.arguments for each in gym.look_ups()] == [ASKED, {"week": 4}]


def test_what_you_typed_stays(gym: Gym) -> None:
    typed = WriteCells(gym.row_id(0), 1, {gym.column_id("Weight"): 70})
    mine = dataclasses.replace(change(typed), artifact_id=SHEET_ID)
    done(run(gym.world.store.save(mine)))
    told = gym.told(looks(), fills())
    assert "Left as they were" in told
    assert gym.log()[0] == ("2026-01-10", "Squat", 70)


def test_the_rest_goes_only_when_asked(gym: Gym) -> None:
    gym.told(looks(), fills(take_out_rest=True))
    assert [row[1] for row in gym.log()] == ["Squat", "Press"]
    gym.gym.says = answer(PRESS)
    gym.told(looks(), fills(take_out_rest=True))
    assert [row[1] for row in gym.log()] == ["Press"]


def test_two_look_ups_never_take_each_others_rows(gym: Gym) -> None:
    told = gym.told(looks(), fills(), looks({"week": 4}), fills(take_out_rest=True))
    assert fill_sheet.TAKES_EACH_OTHERS in told
    assert len(gym.log()) == 3


def test_a_run_past_the_most_look_ups_is_told_what_to_do_instead(
    gym: Gym, monkeypatch: pytest.MonkeyPatch
) -> None:
    # So many calls that the run would reach its own limit first.
    monkeypatch.setattr(fill_sheet, "MOST_LOOK_UPS", 2)
    weeks = [{"week": number} for number in range(3)]
    asked = [call for week in (*weeks, weeks[0]) for call in (looks(week), fills())]
    *_, one_more, _, again = map(plain_text, gym.calls(*asked))
    assert fill_sheet.TOO_MANY.format(most=2) in one_more
    # One it made before may be made again.
    assert "Rows in the answer" in again
    assert [each.arguments for each in gym.look_ups()] == [{"week": 1}, {"week": 0}]


def test_an_answer_too_long_for_the_model_is_read_whole(gym: Gym) -> None:
    gym.gym.cap = 2_000
    many = [session("2026-01-12", f"Press {n}", n) for n in range(1, 200)]
    gym.gym.says = answer(*many)
    told = gym.told(looks(), fills())
    assert "Rows in the answer: 199." in told
    assert len(gym.log()) == 201


def test_the_newest_answer_is_used(gym: Gym) -> None:
    gym.calls(looks())
    gym.gym.says = answer(PRESS)
    told = gym.told(looks(), looks({"week": 4}), fills())
    assert "Rows in the answer: 1." in told
    assert gym.look_ups()[0].arguments == {"week": 4}


def refused_with(why: str) -> Callable[[str], bool]:
    return lambda told: why in told and told.endswith("Nothing was changed.")


@pytest.mark.parametrize(
    ("asked", "why"),
    [
        ((fills(),), fill_sheet.NOT_CALLED.format(tool=FIND)),
        ((looks(), fills(tool="read_file")), "Write the rows with change_artifact"),
        ((looks(), fills(id=ARTIFACT)), "give that id"),
        ((looks(), fills(table="p-00000000000f")), "Give table"),
        ((looks(), fills({"column": "Kilos", "found_at": "kilos"})), "no column Kilos"),
        ((looks(), fills({"column": "Pounds", "found_at": "kilos"})), "worked out"),
        ((looks(), fills(COLUMNS[0], COLUMNS[0])), "Give each column once"),
        ((looks(), fills(COLUMNS[0])), "every column marked `key`: Day, Exercise"),
        ((looks(), fills(*COLUMNS[:2], {"column": "Weight", "found_at": "kg"})), "kg"),
        ((looks(), fills(rows_at="items")), "sessions"),
        (
            (looks(), fills(*COLUMNS[:2], {"column": "Done", "found_at": "kilos"})),
            "is no tick",
        ),
    ],
)
def test_what_can_not_be_filled_is_refused_with_the_way_that_works(
    gym: Gym, asked: tuple[ToolCallPart, ...], why: str
) -> None:
    before = gym.world.now(SHEET_ID)
    result = gym.calls(*asked)[-1]
    assert why in plain_text(result), plain_text(result)
    assert result["refused"] is True
    assert gym.world.now(SHEET_ID) == before
    assert gym.look_ups() == ()


def test_a_look_up_that_failed_gave_nothing(gym: Gym) -> None:
    gym.gym.is_error = True
    assert "gave nothing in this run yet" in gym.told(looks(), fills())


def test_only_a_jobs_run_is_told_of_it() -> None:
    kinds = ("document", "sheet")
    names = {entry.spec.name for entry in job_artifact_entries(kinds)}
    assert fill_sheet.FILL_SHEET in names
    assert fill_sheet.FILL_SHEET not in {
        entry.spec.name for entry in artifact_entries(kinds)
    }
    assert fill_sheet.FILL_SHEET not in {
        entry.spec.name for entry in job_artifact_entries(("document",))
    }
    left = rehearsal_tools(job_artifact_entries(kinds))
    assert fill_sheet.FILL_SHEET not in {entry.spec.name for entry in left}
