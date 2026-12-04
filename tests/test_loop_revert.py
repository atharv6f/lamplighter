"""`loop revert` and `loop withdraw`: going back, and a candidate taken off."""

import argparse
import asyncio
import io
from pathlib import Path

import pytest

from lamplighter.adapters import CountingIds
from lamplighter.app.active_config import NO_CONFIG
from lamplighter.app.config import read_place
from lamplighter.app.loop_commands import add_loop_parts, loop_command
from lamplighter.app.loop_parts import LoopParts
from lamplighter.ports import (
    Approval,
    Event,
    Failure,
    FailureKind,
    MoveRow,
    OverrideRow,
    RevertedMove,
    RolloutRow,
    WithdrawnMove,
)
from tests.bench_kit import Bench
from tests.rollout_kit import in_share, override, whole_rollout
from tests.test_folder_writes import NEW_SKILL, SKILL, SKILL_FILE, Own
from tests.test_loop_try import Landing, no_models

YOU = Approval(kind="you", rule=None)


class Racing(Landing):
    """The fake ledger, adding one row of `racing` before each row it is given."""

    def __init__(self) -> None:
        super().__init__()
        self.racing: list[RolloutRow] = []

    async def append(self, row: RolloutRow) -> Failure | None:
        if self.racing:
            assert await super().append(self.racing.pop(0)) is None
        return await super().append(row)


class Refusing(Landing):
    """The fake ledger, refusing every row with a made-up reason once `refusing`.

    Rows in `landing` are still added first.
    """

    def __init__(self, kind: FailureKind = "unavailable") -> None:
        super().__init__()
        self.refusing = False
        self.kind: FailureKind = kind

    async def append(self, row: RolloutRow) -> Failure | None:
        if self.refusing:
            while self.landing:
                landed = await super(Landing, self).append(self.landing.pop(0))
                assert landed is None
            return Failure(
                kind=self.kind,
                effect="none",
                message="Made-up refusal.",
                source="test",
            )
        return await super().append(row)


class WrittenThenFailed(Landing):
    """The fake ledger, writing each row once `failing` and then answering a failure.

    The port allows it: a flush can fail after the row's line is written.
    Rows in `landing` are added first, as the fake's base class does.
    """

    def __init__(self) -> None:
        super().__init__()
        self.failing = False

    async def append(self, row: RolloutRow) -> Failure | None:
        added = await super().append(row)
        if not self.failing or added is not None:
            return added
        return Failure(
            kind="unavailable", effect="unknown", message="Made-up.", source="test"
        )


class Back:
    """The `loop` commands on your folder with the made-up skill, and the fakes."""

    def __init__(self, tmp_path: Path) -> None:
        self.own = Own(tmp_path)
        self.bench = Bench(tmp_path / "bench-kit")
        self.rollout: Landing = Racing()
        self.ids = CountingIds("loop")
        self.revision = "5" * 40
        self.terminal = True
        self.typed: str | None = "yes"
        self.asked: list[str] = []
        self.out = io.StringIO()
        self.errors = io.StringIO()
        # The store's log, by session; a session not here has no events.
        self.logs: dict[str, tuple[Event, ...] | Failure] = {}

    def ask(self, question: str) -> str | None:
        self.asked.append(question)
        return self.typed

    async def read_log(self, session_id: str) -> tuple[Event, ...] | Failure:
        return self.logs.get(session_id, ())

    def racing(self, rows: list[RolloutRow]) -> None:
        """Add each row just before one row the command appends."""
        assert isinstance(self.rollout, Racing)
        self.rollout.racing = rows

    def parts(self) -> LoopParts:
        return LoopParts(
            rollout=self.rollout,
            configs=self.own.configs,
            settings_file=self.own.settings,
            place=read_place(self.own.settings),
            models=no_models,
            bench=self.bench.parts(),
            clock=self.bench.clock,
            ids=self.ids,
            revision=self.revision,
            ask=self.ask if self.terminal else None,
            read_log=self.read_log,
            out=self.out,
            errors=self.errors,
        )

    def add(self, *rows: RolloutRow) -> None:
        for row in rows:
            assert asyncio.run(self.rollout.append(row)) is None

    def rows(self) -> list[RolloutRow]:
        found = asyncio.run(self.rollout.rows())
        assert not isinstance(found, Failure)
        return list(found)

    def run(self, *words: str) -> int:
        parser = argparse.ArgumentParser()
        add_loop_parts(parser)
        return asyncio.run(loop_command(parser.parse_args(words), self.parts()))

    def refused(self, *words: str) -> str:
        rows = self.rows()
        assert self.run(*words) == 1
        assert self.rows() == rows
        return self.errors.getvalue()

    def lines(self) -> list[str]:
        return self.out.getvalue().splitlines()


@pytest.fixture
def back(tmp_path: Path) -> Back:
    return Back(tmp_path)


def last_revert(back: Back) -> RevertedMove:
    row = back.rows()[-1]
    assert isinstance(row, MoveRow) and isinstance(row.body, RevertedMove)
    assert (row.by, row.body.approved_by, row.code_revision) == (
        "command",
        YOU,
        "5" * 40,
    )
    return row.body


def test_a_revert_goes_back_and_puts_your_folder_back(back: Back) -> None:
    own = back.own
    back.add(*whole_rollout(own.new, own.old))
    own.put_file(SKILL_FILE, NEW_SKILL)
    assert back.run("revert") == 0, back.errors.getvalue()
    body = last_revert(back)
    assert (body.to, body.leaves) == (own.old, own.new)
    assert own.text(SKILL_FILE) == SKILL
    assert back.lines() == [
        f"Config {own.old[:12]} is in use again. Runs still open on config"
        f" {own.new[:12]} end at the service's next look.",
        f"Wrote {SKILL_FILE} in your folder.",
    ]


def test_a_revert_of_your_own_config_use_leaves_your_folder(back: Back) -> None:
    own = back.own
    back.add(override(own.old, None), override(own.new, own.old))
    own.put_file(SKILL_FILE, NEW_SKILL)
    assert back.run("revert") == 0, back.errors.getvalue()
    assert own.text(SKILL_FILE) == NEW_SKILL
    assert back.lines()[1:] == [
        "Your draft differs from the config in use in 1 places. See lamplighter"
        " config status."
    ]


def test_a_revert_with_no_config_before_is_refused(back: Back) -> None:
    assert back.refused("revert") == f"{NO_CONFIG}\n"
    back.add(override(back.own.old, None))
    back.errors.truncate(0)
    assert back.refused("revert").endswith("No config was in use before this one.\n")


def test_a_revert_to_a_config_never_in_use_is_refused(back: Back) -> None:
    own = back.own
    back.add(override(own.old, None))
    never = own.new[:8]
    assert back.refused("revert", "--to", never) == (
        f"No config that has been in use is named {never!r}. Give at least 8"
        " characters of its id.\n"
    )
    back.errors.truncate(0)
    back.errors.seek(0)
    assert back.refused("revert", "--to", own.old[:7]).startswith("No config")
    back.errors.truncate(0)
    back.errors.seek(0)
    assert back.refused("revert", "--to", own.old) == (
        f"Config {own.old[:12]} is the config in use.\n"
    )


def test_a_revert_may_go_to_a_config_an_earlier_revert_left(back: Back) -> None:
    own = back.own
    back.add(override(own.old, None), override(own.new, own.old))
    assert back.run("revert") == 0
    assert back.run("revert", "--to", own.new[:8]) == 0, back.errors.getvalue()
    body = last_revert(back)
    assert (body.to, body.leaves) == (own.new, own.old)


def test_a_row_that_lands_first_makes_the_revert_built_again(back: Back) -> None:
    own = back.own
    third = own.stored(own.base)
    back.add(override(own.old, None), override(own.new, own.old))
    assert isinstance(back.rollout, Racing)
    back.rollout.racing = [override(third, own.new)]
    assert back.run("revert") == 0, back.errors.getvalue()
    landed = back.rows()[-2]
    assert isinstance(landed, OverrideRow) and landed.body.config == third
    body = last_revert(back)
    assert (body.to, body.leaves) == (own.new, third)
    assert back.lines()[:2] == [
        "Another row landed first, so the revert is built again.",
        f"Config {own.new[:12]} is in use again. Runs still open on config"
        f" {third[:12]} end at the service's next look.",
    ]


def test_a_revert_gives_up_after_three_tries(back: Back) -> None:
    own = back.own
    third = own.stored(own.base)
    back.add(override(own.old, None), override(own.new, own.old))
    assert isinstance(back.rollout, Racing)
    back.rollout.racing = [
        override(third, own.new),
        override(own.new, third),
        override(third, own.new),
    ]
    assert back.run("revert") == 1
    assert back.errors.getvalue() == (
        "Other rows landed first 3 times, so nothing was reverted. Try again.\n"
    )
    assert (
        back.lines().count("Another row landed first, so the revert is built again.")
        == 2
    )
    assert not any(isinstance(r, MoveRow) for r in back.rows())


@pytest.mark.parametrize("kind", ["unavailable", "conflict"])
def test_a_revert_the_ledger_refuses_with_no_row_landed_is_refused_once(
    back: Back, kind: FailureKind
) -> None:
    own = back.own
    refusing = Refusing(kind)
    back.rollout = refusing
    back.add(override(own.old, None), override(own.new, own.old))
    refusing.refusing = True
    assert back.refused("revert") == "Made-up refusal.\n"
    assert back.lines() == []


def test_a_revert_during_a_rollout_says_it_ended_it(back: Back) -> None:
    own = back.own
    third = own.stored(own.base)
    rows = in_share(own.new, own.old)
    back.add(override(third, None), *[override(own.old, third), *rows[1:]])
    assert back.run("revert") == 0, back.errors.getvalue()
    assert f"That ended the rollout of candidate {own.new[:12]}." in back.lines()


def test_withdraw_takes_the_candidate_off_your_jobs(back: Back) -> None:
    own = back.own
    back.add(*in_share(own.new, own.old))
    assert back.run("withdraw") == 0, back.errors.getvalue()
    row = back.rows()[-1]
    assert isinstance(row, MoveRow) and isinstance(row.body, WithdrawnMove)
    assert (row.by, row.body.approved_by, row.body.why) == ("command", YOU, "you")
    assert row.body.candidate == own.new
    assert back.lines() == [
        f"Candidate {own.new[:12]} was taken off your jobs, at share."
    ]


def test_withdraw_with_no_candidate_in_rollout_is_refused(back: Back) -> None:
    back.add(override(back.own.old, None))
    assert back.refused("withdraw") == "No candidate is in rollout.\n"


def test_every_loop_command_first_does_the_writes_owed(back: Back) -> None:
    own = back.own
    back.add(*whole_rollout(own.new, own.old))
    assert back.refused("withdraw") == "No candidate is in rollout.\n"
    assert own.text(SKILL_FILE) == NEW_SKILL
    assert back.lines() == [f"Wrote {SKILL_FILE} in your folder."]


def test_a_loop_command_stops_when_the_owed_writes_cannot_be_read(
    back: Back,
) -> None:
    # The promoted config is not in the store, so its text cannot be read.
    back.add(*whole_rollout("f" * 64, back.own.old))
    said = back.refused("withdraw")
    assert "f" * 8 in said and "rollout" not in said


def test_a_revert_written_though_its_answer_failed_is_not_added_twice(
    back: Back,
) -> None:
    own = back.own
    third = own.stored(own.base)
    ledger = WrittenThenFailed()
    back.rollout = ledger
    back.add(
        override(third, None), override(own.old, third), override(own.new, own.old)
    )
    ledger.failing = True
    assert back.run("revert") == 0, back.errors.getvalue()
    reverts = [r for r in back.rows() if isinstance(r, MoveRow)]
    assert len(reverts) == 1
    body = last_revert(back)
    assert (body.to, body.leaves) == (own.old, own.new)


def test_a_failure_of_the_ledger_itself_is_not_built_again(back: Back) -> None:
    own = back.own
    third = own.stored(own.base)
    refusing = Refusing()
    back.rollout = refusing
    back.add(override(own.old, None), override(own.new, own.old))
    refusing.refusing = True
    # A row lands as the refusal is given, and the refusal is still not
    # one of the ledger's rules.
    refusing.landing = [override(third, own.new)]
    assert back.run("revert") == 1
    assert back.errors.getvalue() == "Made-up refusal.\n"
    assert "built again" not in back.out.getvalue()
