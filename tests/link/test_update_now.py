"""The round arrow: the look-ups of a sheet made again, with no model."""

import dataclasses
from collections.abc import Iterator
from datetime import UTC, timedelta
from pathlib import Path

import pytest

from lamplighter.adapters import FakeWordReader, FakeWorkbookReader
from lamplighter.adapters.markdown_documents import MarkdownDocuments
from lamplighter.adapters.sqlite import SqliteEventLog
from lamplighter.app.link import OwnParts
from lamplighter.app.link.act_runner import Plan, Written
from lamplighter.app.link.artifact_change import ChangeParts
from lamplighter.app.link.artifacts import ArtifactParts
from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.update_now import (
    UpdateParts,
    artifact_look_up,
    artifact_update_now,
)
from lamplighter.app.readers import ArtifactReader
from lamplighter.core import ReadsInUse, artifact_parts, look_up_again
from lamplighter.core.connector_grant import GrantedSet
from lamplighter.core.policy import Rule
from lamplighter.ports import (
    ByLamplighter,
    Failure,
    FilledColumn,
    SavedLookUp,
    ServerQuestion,
    TakeOutPart,
    WriteCells,
    utc_text,
)
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import (
    ArtifactLookUpParams,
    ArtifactLookUpReturns,
    ArtifactUpdateNowParams,
    ArtifactUpdateNowReturns,
)
from tests.artifact_kit import ARTIFACT, RUN, World, change, done, new, open_world, text
from tests.link.test_notices import context_of
from tests.look_up_kit import (
    ASKED,
    BOOK,
    FIND,
    GYM,
    GYM_SET,
    MadeUpGym,
    answer,
    session,
)
from tests.page_kit import SHEET_ID, SHEETS, add_a_tab, make_page, make_sheet
from tests.sheet_kit import NO_EXCEL
from tests.sqlite.helpers import run
from tests.things_kit import things_with

ALLOW = Rule("all", "allow")
RAN_AT = "2026-01-10T07:00:00Z"
SQUAT = session("2026-01-10", "Squat", 65)
PRESS = session("2026-01-12", "Press", 40)


class Arrow:
    """A page over the training log, a look-up kept with it, and a press."""

    def __init__(self, folder: Path) -> None:
        self.world: World = open_world(folder)
        make_sheet(self.world.store, by=RUN)
        make_page(self.world.store, self.world.library)
        self.gym = MadeUpGym(answer(SQUAT, PRESS))
        self.rules: tuple[Rule, ...] = (ALLOW,)
        self.sets: tuple[GrantedSet, ...] = (GYM_SET,)
        self.presses = 0

    def look_up(
        self, tool: str = FIND, week: int = 3, rest: bool = False
    ) -> SavedLookUp:
        parts = self.world.now(SHEET_ID).parts
        ids = {part.name: part.part_id for part in parts}
        places = {"Day": "start.dateTime", "Exercise": "what", "Weight": "kilos"}
        return SavedLookUp(
            ids["Training"],
            tool,
            {"week": week},
            "sessions",
            tuple(FilledColumn(ids[name], at) for name, at in places.items()),
            rest,
            "s-monday",
            RAN_AT,
        )

    def keep(self, *look_ups: SavedLookUp) -> None:
        self.world.changes += 1
        made = change(change_id=f"run-{self.world.changes}")
        made = dataclasses.replace(made, artifact_id=SHEET_ID, look_ups=look_ups)
        done(run(self.world.store.save(made)))

    def context(self) -> LinkContext:
        world = self.world
        changes = artifact_parts.ArtifactParts(
            world.store,
            world.library,
            world.comments,
            {"sheet": SHEETS, "document": MarkdownDocuments()},
            FakeWorkbookReader(),
            FakeWordReader(),
            NO_EXCEL,
        )

        async def reads(private: bool) -> ReadsInUse | None | Failure:
            return ReadsInUse(self.gym, self.rules, self.sets)

        own = OwnParts(
            [
                things_with({"artifact": ArtifactReader(world.library)}),
                ArtifactParts(world.library),
                ChangeParts(changes),
                UpdateParts(reads, lambda: UTC),
            ]
        )
        log = SqliteEventLog(world.connection, {}, 200_000)
        return dataclasses.replace(context_of(log), own=own, clock=world.clock)

    def prepared(self, artifact: str = ARTIFACT, again: bool = False) -> object:
        """Do what comes before the lock."""
        self.presses += not again
        params = ArtifactUpdateNowParams(
            request_id=f"press-{self.presses}", artifact=artifact
        )
        found = run(artifact_update_now(self.context(), params, "mac"))
        if isinstance(found, Refusal | Failure):
            return found

        async def planned() -> object:
            return await found(self.context(), params, "mac")

        def under_the_lock() -> object:
            plan = run(planned())
            assert isinstance(plan, Plan) and isinstance(plan.way, Written)
            return run(plan.way.write())  # type: ignore[arg-type]

        return under_the_lock

    def press(self, artifact: str = ARTIFACT) -> object:
        ready = self.prepared(artifact)
        return ready() if callable(ready) else ready

    def updated(self, artifact: str = ARTIFACT) -> ArtifactUpdateNowReturns:
        answered = self.press(artifact)
        assert isinstance(answered, ArtifactUpdateNowReturns), answered
        return answered

    def refused(self) -> str:
        before = self.world.now(SHEET_ID), self.kept()
        found = self.press()
        assert isinstance(found, Refusal), found
        assert found.reason == "look_up_failed"
        assert (self.world.now(SHEET_ID), self.kept()) == before
        return found.message.text

    def kept(self) -> tuple[SavedLookUp, ...]:
        found = run(self.world.library.look_ups(SHEET_ID))
        assert isinstance(found, tuple)
        return found

    def when(self, artifact: str = ARTIFACT) -> str | None:
        params = ArtifactLookUpParams(artifact=artifact)
        found = run(artifact_look_up(self.context(), params))
        assert isinstance(found, ArtifactLookUpReturns), found
        return found.looked_at

    def column(self, name: str) -> str:
        parts = self.world.now(SHEET_ID).parts
        return next(part.part_id for part in parts if part.name == name)

    def log(self) -> list[tuple[object, object]]:
        parts = self.world.now(SHEET_ID).parts
        what, kilos = self.column("Exercise"), self.column("Weight")
        rows = [part.body for part in parts if part.kind == "row"]
        return [(row.get(what), row.get(kilos)) for row in rows]


@pytest.fixture
def arrow(tmp_path: Path) -> Iterator[Arrow]:
    made = Arrow(tmp_path)
    yield made
    made.world.connection.close()


@pytest.mark.parametrize("artifact", [ARTIFACT, SHEET_ID])
def test_a_press_looks_the_same_up_and_writes_it(arrow: Arrow, artifact: str) -> None:
    arrow.keep(arrow.look_up())
    assert arrow.when(artifact) == RAN_AT
    done_now = arrow.updated(artifact)
    assert arrow.gym.asked == [(FIND, ASKED)]
    assert arrow.log() == [("Squat", 65), ("Row", None), ("Press", 40)]
    assert done_now.changed and done_now.version == 2
    assert done_now.looked_at == arrow.when(artifact) != RAN_AT
    versions = run(arrow.world.library.versions(SHEET_ID))
    assert isinstance(versions, tuple)
    assert versions[0].by == ByLamplighter()
    assert arrow.world.now(SHEET_ID).head.outside


@pytest.mark.parametrize("artifact", [ARTIFACT, SHEET_ID])
def test_a_sheet_that_got_a_tab_is_still_looked_up(arrow: Arrow, artifact: str) -> None:
    arrow.keep(arrow.look_up())
    add_a_tab(arrow.world)
    add_a_tab(arrow.world, ARTIFACT)
    assert arrow.updated(artifact).changed
    assert arrow.log() == [("Squat", 65), ("Row", None), ("Press", 40)]


def test_nothing_new_is_said_and_the_time_moves(arrow: Arrow) -> None:
    arrow.keep(arrow.look_up())
    arrow.updated()
    arrow.world.clock.wall += timedelta(minutes=5)
    again = arrow.updated()
    assert not again.changed and again.version == 2
    assert again.looked_at == arrow.when() == utc_text(arrow.world.clock.now())


def test_every_look_up_is_made_again(arrow: Arrow) -> None:
    arrow.keep(arrow.look_up(), arrow.look_up(week=4))
    arrow.updated()
    assert [asked for _, asked in arrow.gym.asked] == [{"week": 3}, {"week": 4}]
    assert len(arrow.log()) == 3
    assert len({each.looked_at for each in arrow.kept()}) == 1


def test_the_oldest_of_several_is_the_time_shown(arrow: Arrow) -> None:
    later = dataclasses.replace(arrow.look_up(week=4), looked_at="2026-01-10T07:09:00Z")
    arrow.keep(later, arrow.look_up())
    assert arrow.when() == RAN_AT


def test_what_you_decided_by_hand_stays(arrow: Arrow) -> None:
    arrow.keep(arrow.look_up(rest=True))
    rows = [p for p in arrow.world.now(SHEET_ID).parts if p.kind == "row"]
    typed = WriteCells(rows[0].part_id, 1, {arrow.column("Weight"): 70})
    mine = change(typed, change_id="typed")
    done(run(arrow.world.store.save(dataclasses.replace(mine, artifact_id=SHEET_ID))))
    arrow.updated()
    assert arrow.log() == [("Squat", 70), ("Press", 40)]
    pressed = [p for p in arrow.world.now(SHEET_ID).parts if p.kind == "row"][1]
    out = change(TakeOutPart(pressed.part_id, 3), change_id="out")
    done(run(arrow.world.store.save(dataclasses.replace(out, artifact_id=SHEET_ID))))
    arrow.updated()
    assert arrow.log() == [("Squat", 70)]


def test_a_name_that_no_thing_has_today_only_empties_the_cell(arrow: Arrow) -> None:
    arrow.keep(arrow.look_up())
    bare = {"start": {"dateTime": "2026-01-10"}, "what": "Squat"}
    arrow.gym.says = answer(bare)  # type: ignore[arg-type]
    arrow.updated()
    assert arrow.log()[0] == ("Squat", None)


def test_what_a_run_found_meanwhile_stays(arrow: Arrow) -> None:
    arrow.keep(arrow.look_up())
    ready = arrow.prepared()
    tuesday = dataclasses.replace(
        arrow.look_up(), session_id="s-tuesday", looked_at="2026-01-11T07:00:00Z"
    )
    arrow.keep(tuesday)
    assert callable(ready)
    answered = ready()
    assert isinstance(answered, ArtifactUpdateNowReturns)
    assert answered.looked_at == tuesday.looked_at
    assert len(arrow.log()) == 2


def test_the_same_press_after_a_kill_writes_once(arrow: Arrow) -> None:
    arrow.keep(arrow.look_up())
    arrow.updated()
    version = arrow.world.now(SHEET_ID).version
    ready = arrow.prepared(again=True)
    assert callable(ready) and isinstance(ready(), ArtifactUpdateNowReturns)
    assert arrow.world.now(SHEET_ID).version == version


def test_nothing_to_look_up_is_told(arrow: Arrow) -> None:
    assert arrow.when() is None
    found = arrow.press()
    assert isinstance(found, Refusal) and found.reason == "no_such"
    assert arrow.gym.asked == []


def test_an_artifact_of_another_type_has_no_look_up(arrow: Arrow) -> None:
    made = dataclasses.replace(new(text(900, "Hi.")), artifact_id="a-00000000000c")
    done(run(arrow.world.store.make(made)))
    assert arrow.when("a-00000000000c") is None


FAULT = Failure("unavailable", "none", "made up", "gym")


@pytest.mark.parametrize(
    ("says", "told"),
    [
        (dataclasses.replace(FAULT, kind="needs_user"), look_up_again.SIGN_IN),
        (FAULT, look_up_again.NO_ANSWER),
        (ServerQuestion("gym", "Sure?", "yes", "Yes"), look_up_again.SAID_NO),
    ],
)
def test_an_account_that_gives_nothing_changes_nothing(
    arrow: Arrow, says: Failure | ServerQuestion, told: str
) -> None:
    arrow.keep(arrow.look_up())
    arrow.gym.says = says
    assert arrow.refused() == told.format(account="Gym: Work")


def test_an_answer_that_is_an_error_changes_nothing(arrow: Arrow) -> None:
    arrow.keep(arrow.look_up())
    arrow.gym.is_error = True
    assert arrow.refused() == look_up_again.SAID_NO.format(account="Gym: Work")


@pytest.mark.parametrize("says", ["No sessions.", '{"total": 0}', "[1]"])
def test_an_answer_of_another_shape_changes_nothing(arrow: Arrow, says: str) -> None:
    arrow.keep(arrow.look_up(rest=True))
    arrow.gym.says = says
    told = arrow.refused()
    assert "next run can put it right" in told and "change_artifact" not in told


def test_one_look_up_that_fails_leaves_the_other_unwritten(arrow: Arrow) -> None:
    arrow.keep(arrow.look_up(), arrow.look_up(tool="gym__gone"))
    arrow.refused()


def test_what_you_turned_off_is_not_asked(arrow: Arrow) -> None:
    arrow.keep(arrow.look_up())
    arrow.rules = (ALLOW, Rule("never", "deny", tool=FIND))
    assert "You turned off" in arrow.refused()
    arrow.rules, arrow.sets = (ALLOW,), ()
    assert arrow.refused() == look_up_again.NOT_CONNECTED
    arrow.sets = (
        dataclasses.replace(GYM_SET, account=dataclasses.replace(GYM, use="private")),
    )
    assert arrow.refused() == look_up_again.NOT_CONNECTED
    assert arrow.gym.asked == []


def test_a_tool_that_asks_is_not_asked_about_again(arrow: Arrow) -> None:
    arrow.keep(arrow.look_up())
    arrow.rules = (Rule("ask", "ask", tool=FIND),)
    assert arrow.updated().changed


def test_only_a_read_is_ever_called(arrow: Arrow) -> None:
    arrow.keep(arrow.look_up(tool=BOOK))
    assert "You turned off" in arrow.refused()
    assert arrow.gym.asked == []


def test_what_only_models_here_may_read_stays_marked_so(arrow: Arrow) -> None:
    made = change(change_id="run-here")
    done(
        run(
            arrow.world.store.save(
                dataclasses.replace(
                    made,
                    artifact_id=SHEET_ID,
                    asker="private_run",
                    look_ups=(arrow.look_up(),),
                )
            )
        )
    )
    arrow.updated(SHEET_ID)
    assert not arrow.kept()[0].only_here
    at_home = dataclasses.replace(GYM, use="private")
    arrow.sets = (dataclasses.replace(GYM_SET, account=at_home),)
    arrow.updated(SHEET_ID)
    assert arrow.kept()[0].only_here
    arrow.sets = (GYM_SET,)
    arrow.updated(SHEET_ID)
    assert arrow.kept()[0].only_here, "the rows from before are still there"
