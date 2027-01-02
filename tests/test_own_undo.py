"""The undo of a change of a skill or a job, made in a chat."""

import asyncio
from pathlib import Path

import pytest

from lamplighter.adapters import FakeCompensator
from lamplighter.app.job_changing import CHANGE_JOB, JobChanges
from lamplighter.app.own_undo import (
    CHANGED_SINCE,
    NEEDS_THE_SERVICE,
    NO_TIME_LEFT,
    OwnStores,
    OwnUndo,
)
from lamplighter.app.skill_changing import CHANGE_SKILL
from lamplighter.app.skill_making import PROPOSE_SKILL
from lamplighter.core.undo_step import NO_CONNECTORS
from lamplighter.ports import (
    Compensated,
    Failure,
    JsonObject,
    JsonValue,
    OwnChange,
    Plan,
    ToolResult,
    own_change_of,
    undo_of,
)
from tests.job_tools_kit import JobsBench
from tests.skill_kit import LETTERS, SkillKit

MARKS: JsonObject = {
    "kept_here": False,
    "outside": False,
    "from_chat": "chat-1",
    "from_run": "run-1",
}
CHANGE: JsonObject = {
    "skill": "letters",
    "changes": [{"old": "- Sign with a name.", "new": "- Sign with first names."}],
    "what_changed": "Signed with first names",
    "outside": False,
}
MADE: JsonObject = {
    "name": "whole-log",
    "description": "How to read a log.",
    "body": "Read all of it first.\n",
    "outside": False,
}


class Bench:
    """The made-up skills and jobs, with the undo of both."""

    def __init__(self, folder: Path) -> None:
        for name in ("skills", "jobs"):
            (folder / name).mkdir()
        self.kit = SkillKit(folder / "skills")
        self.jobs = JobsBench(folder / "jobs")
        self.told = 0
        own = OwnStores(
            self.kit.stores, self.jobs.parts().saved, self.jobs.clock, self._tell
        )
        self.undo = OwnUndo(own, None)

    def _tell(self) -> None:
        self.told += 1

    def undone(self, recipe: JsonObject | None) -> Compensated | Failure:
        assert recipe is not None
        return asyncio.run(self.undo.compensate(recipe))

    def skill(self, tool: str, arguments: JsonObject) -> JsonObject | None:
        plan = asyncio.run(self.kit.tool.plan(tool, arguments))
        assert isinstance(plan, Plan), plan
        self.kit.applied(tool, arguments, plan)
        return plan.undo

    def job(self, **fields: JsonValue) -> JsonObject | None:
        tool = JobChanges(self.jobs.parts())
        arguments: JsonObject = {**MARKS, "job": "tide-watch", **fields}
        plan = asyncio.run(tool.plan(CHANGE_JOB, arguments))
        assert isinstance(plan, Plan), plan
        done = asyncio.run(tool.apply(CHANGE_JOB, arguments, plan))
        assert isinstance(done, ToolResult) and not done.is_error, done
        return plan.undo


@pytest.fixture
def bench(tmp_path: Path) -> Bench:
    return Bench(tmp_path)


def test_a_changed_skill_is_put_back_and_the_change_is_kept(bench: Bench) -> None:
    recipe = bench.skill(CHANGE_SKILL, CHANGE)
    assert bench.kit.in_use() != LETTERS
    assert isinstance(bench.undone(recipe), Compensated)
    assert bench.kit.in_use() == LETTERS == bench.kit.file("letters").read_text()
    assert bench.told == 1
    # The text it took back is still there to go back to.
    assert "first names" in bench.kit.history().earlier[0].text


def test_a_skill_the_chat_made_is_taken_out_and_can_be_made_again(bench: Bench) -> None:
    recipe = bench.skill(PROPOSE_SKILL, MADE)
    assert bench.kit.file("whole-log").exists()
    assert isinstance(bench.undone(recipe), Compensated)
    assert not bench.kit.file("whole-log").exists()
    assert bench.kit.history("whole-log").current is None
    bench.skill(PROPOSE_SKILL, MADE)
    assert bench.kit.history("whole-log").current is not None


def test_a_skill_changed_since_is_left_as_it_is(bench: Bench) -> None:
    recipe = bench.skill(CHANGE_SKILL, CHANGE)
    more: JsonObject = {**CHANGE, "changes": [{"old": "", "new": "- Add the date."}]}
    second = bench.skill(CHANGE_SKILL, more)
    held = bench.kit.in_use()
    found = bench.undone(recipe)
    assert isinstance(found, Failure)
    assert (found.message, found.effect) == (CHANGED_SINCE, "none")
    assert bench.kit.in_use() == held and bench.told == 0
    # Newest first, each change of the chat can go.
    assert isinstance(bench.undone(second), Compensated)
    assert isinstance(bench.undone(recipe), Compensated)
    assert bench.kit.in_use() == LETTERS


def test_an_edit_of_yours_not_in_use_yet_is_never_lost(bench: Bench) -> None:
    recipe = bench.skill(CHANGE_SKILL, CHANGE)
    mine = bench.kit.in_use() + "- Still thinking.\n"
    bench.kit.write("letters", mine)
    found = bench.undone(recipe)
    assert isinstance(found, Failure) and found.message == CHANGED_SINCE
    assert bench.kit.file("letters").read_text() == mine


@pytest.mark.parametrize(
    "fields",
    [{"every_minutes": 60}, {"name": "Tides"}, {"brief": "Say it."}, {"paused": True}],
)
def test_a_job_is_put_back_whole(bench: Bench, fields: JsonObject) -> None:
    before = bench.jobs.job("tide-watch")
    recipe = bench.job(**fields)
    assert bench.jobs.job("tide-watch") != before
    assert isinstance(bench.undone(recipe), Compensated)
    assert bench.jobs.job("tide-watch") == before


def test_a_job_changed_since_is_left_as_it_is(bench: Bench) -> None:
    recipe = bench.job(every_minutes=60)
    bench.job(name="Tides")
    held = bench.jobs.job("tide-watch")
    found = bench.undone(recipe)
    assert isinstance(found, Failure) and found.message == CHANGED_SINCE
    assert bench.jobs.job("tide-watch") == held


def test_a_job_is_not_put_back_to_a_time_that_has_passed(bench: Bench) -> None:
    bench.job(once="2099-01-05 09:00")
    recipe = bench.job(every_minutes=60)
    assert recipe is not None
    change = own_change_of(recipe)
    assert change is not None and isinstance(change.before, dict)
    past: JsonObject = {
        **change.before,
        "starts": [{"kind": "once", "at": "2001-01-05 09:00"}],
    }
    found = bench.undone(undo_of(OwnChange("job", "tide-watch", past, change.after)))
    assert isinstance(found, Failure) and found.message == NO_TIME_LEFT, found


def test_what_gives_a_job_more_has_no_undo_in_the_chat(bench: Bench) -> None:
    bench.job(paused=True)
    changes: tuple[JsonObject, ...] = ({"paused": False}, {"accounts": ["notes"]})
    for fields in changes:
        assert bench.job(**fields) is None


def test_all_else_goes_to_the_connectors(bench: Bench) -> None:
    note: JsonObject = {
        "kind": "compensate",
        "v": 1,
        "server": "notes",
        "tool": "delete_note",
        "arguments": {"id": "n1"},
    }
    found = bench.undone(note)
    assert isinstance(found, Failure) and found.message == NO_CONNECTORS
    fake = FakeCompensator({"notes": ["delete_note"]})
    asyncio.run(OwnUndo(None, fake).compensate(note))
    assert fake.calls == [note]
    recipe = bench.job(name="Tides")
    assert recipe is not None
    alone = asyncio.run(OwnUndo(None, fake).compensate(recipe))
    assert isinstance(alone, Failure) and alone.message == NEEDS_THE_SERVICE
