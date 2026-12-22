"""The loop at a glance and a change of its settings, on a made-up bench and rollout."""

import dataclasses
import math
from pathlib import Path

import pytest

from lamplighter.app.link.improvement import improvement_get
from lamplighter.app.loop_settings import LoopSettings, read_loop_settings
from lamplighter.core import month_machine_seconds, month_of, month_spend
from lamplighter.ports import Failure, utc_text
from lamplighter.ports.owner_records import (
    ImprovementGetParams,
    ImprovementGetReturns,
    ImprovementSetParams,
    Move,
    WhoApproved,
)
from tests.link.act_kit import Linked, asked, linked, present, refused, run
from tests.owner_link.own_parts import parts_reading
from tests.rollout_kit import AT, gate_passed
from tests.test_loop_try import Trying

DOLLAR = 1_000_000


class Glance:
    """The made-up loop of `Trying`, and a link holding its parts."""

    def __init__(self, tmp_path: Path) -> None:
        self.kit = Trying(tmp_path)
        self.link: Linked = linked(
            tmp_path, self.kit.bench.clock, self.kit.improvement_parts()
        )

    def get(self) -> ImprovementGetReturns:
        found = run(improvement_get(self.link.context, ImprovementGetParams()))
        assert isinstance(found, ImprovementGetReturns), found
        return found

    def set(self, params: ImprovementSetParams) -> object:
        return self.link.act("improvement.set", params)

    def settings(self) -> LoopSettings:
        found = read_loop_settings(self.kit.settings)
        assert isinstance(found, LoopSettings), found
        return found


@pytest.fixture
def glance(tmp_path: Path) -> Glance:
    return Glance(tmp_path)


def test_the_glance_names_the_config_in_use_the_limits_and_the_wait(
    glance: Glance,
) -> None:
    found = glance.get()
    kit = glance.kit
    assert found.active == kit.active and found.go_back_to is None
    assert found.in_rollout is None
    ledger = run(kit.bench.ledger.rows())
    rows = run(kit.rollout.rows())
    assert not isinstance(ledger, Failure) and not isinstance(rows, Failure)
    month = month_of(utc_text(kit.bench.clock.now()))
    limits = found.limits
    assert limits.month_cost == glance.settings().month_dollars * DOLLAR
    assert limits.month_spent == month_spend(ledger, rows, month) > 0
    # The A/A experiment the kit ran is the held-out set's one use.
    assert (limits.held_out_uses, limits.held_out_used) == (4, 1)
    seconds = month_machine_seconds(ledger, month)
    assert limits.machine_hours is None
    assert limits.machine_hours_used == math.ceil(seconds / 3600)
    assert not limits.only_idle_on_power
    assert not found.wait.on and found.wait.streak == 0
    you = WhoApproved(by="you", rule=None)
    # Your override put the config in use; the candidate has not moved yet.
    assert found.moves == (Move(at=AT, stage="promoted", approved=you, to=kit.active),)


def test_the_candidate_in_rollout_is_given_with_its_moves_newest_first(
    glance: Glance,
) -> None:
    kit = glance.kit
    kit.append(gate_passed(kit.candidate, kit.active))
    found = glance.get()
    assert found.in_rollout is not None
    assert (found.in_rollout.id, found.in_rollout.stage) == (
        kit.candidate,
        "gate_passed",
    )
    assert [(move.stage, move.candidate) for move in found.moves] == [
        ("gate_passed", kit.candidate),
        ("promoted", None),
    ]


def test_the_mark_moves_with_a_new_row_and_with_the_settings(glance: Glance) -> None:
    kit = glance.kit
    first = glance.link.mark("improvement")
    assert glance.get().rev == first
    kit.append(gate_passed(kit.candidate, kit.active))
    second = glance.link.mark("improvement")
    assert second != first
    kit.set_setting("month_dollars", 7)
    assert glance.link.mark("improvement") not in (first, second)


def test_switching_the_wait_on_asks_for_presence_then_writes_the_table(
    glance: Glance,
) -> None:
    params = ImprovementSetParams(wait_on=True, request_id="r1")
    confirm, lines = asked(glance.set(params), "strong")
    assert lines == [
        ("The wait may put a candidate in use when you say nothing.", "harness")
    ]
    assert not glance.settings().wait
    pressed = glance.set(dataclasses.replace(params, confirm=present(confirm)))
    assert pressed == {"at_pos": 0}
    assert glance.settings().wait and glance.get().wait.on


def test_a_lower_limit_and_a_first_machine_time_limit_are_done_at_once(
    glance: Glance,
) -> None:
    lower = ImprovementSetParams(
        month_cost=10 * DOLLAR, machine_hours=5, request_id="r1"
    )
    assert glance.set(lower) == {"at_pos": 0}
    settings = glance.settings()
    assert (settings.month_dollars, settings.machine_hours) == (10, 5)
    assert glance.get().limits.machine_hours == 5


def test_a_higher_limit_asks_for_presence(glance: Glance) -> None:
    higher = ImprovementSetParams(
        month_cost=(glance.settings().month_dollars + 1) * DOLLAR, request_id="r1"
    )
    _, lines = asked(glance.set(higher), "strong")
    assert lines == [
        (
            f"Trials may spend up to ${glance.settings().month_dollars + 1} a month.",
            "harness",
        )
    ]


@pytest.mark.parametrize(
    ("given", "says"),
    [
        (ImprovementSetParams(month_cost=2_500_000, request_id="r1"), "whole dollars"),
        (ImprovementSetParams(month_cost=0, request_id="r1"), "whole dollars"),
        (ImprovementSetParams(machine_hours=0, request_id="r1"), "must be 1 or more"),
    ],
)
def test_a_limit_that_is_not_whole_or_below_one_is_bad_request(
    glance: Glance, given: ImprovementSetParams, says: str
) -> None:
    before = glance.kit.settings.read_text()
    found = refused(glance.set(given), "bad_request")
    assert says in found.message.text
    assert glance.kit.settings.read_text() == before


def test_settings_as_asked_already_write_nothing(glance: Glance) -> None:
    before = glance.kit.settings.read_text()
    same = ImprovementSetParams(
        month_cost=glance.settings().month_dollars * DOLLAR, request_id="r1"
    )
    assert glance.set(same) == {"at_pos": 0}
    assert glance.kit.settings.read_text() == before


def test_a_loop_table_that_does_not_read_is_refused_and_has_a_mark(
    glance: Glance,
) -> None:
    first = glance.link.mark("improvement")
    text = glance.kit.settings.read_text()
    glance.kit.settings.write_text(text.replace("[loop]", "[loop]\nmade_up = 1", 1))
    found = run(improvement_get(glance.link.context, ImprovementGetParams()))
    assert (
        "keys it does not know: made_up" in refused(found, "bad_request").message.text
    )
    refused(
        glance.set(ImprovementSetParams(wait_on=False, request_id="r1")), "bad_request"
    )
    broken = glance.link.mark("improvement")
    assert broken != first
    # Another mistake is another mark, so a client sees the file changed.
    glance.kit.settings.write_text(text.replace("[loop]", "[loop]\nother = 1", 1))
    assert glance.link.mark("improvement") not in (first, broken)


def test_a_bench_that_cannot_be_built_is_refused(tmp_path: Path) -> None:
    gone = Failure(
        kind="invalid_input",
        effect="none",
        message="bench/bench.toml: made-up problem.",
        source="bench_settings",
    )
    link = linked(tmp_path, Trying(tmp_path).bench.clock, parts_reading(lambda: gone))
    found = run(improvement_get(link.context, ImprovementGetParams()))
    assert refused(found, "bad_request").message.text == gone.message


def test_machine_time_used_counts_a_part_of_an_hour_as_a_whole_one(
    glance: Glance,
) -> None:
    kit = glance.kit
    # A try's experiments run for seconds on the made-up bench.
    assert kit.tried() == 0
    used = glance.get().limits.machine_hours_used
    ledger = run(kit.bench.ledger.rows())
    assert not isinstance(ledger, Failure)
    seconds = month_machine_seconds(ledger, month_of(utc_text(kit.bench.clock.now())))
    assert 0 < seconds < 3600 and used == 1


def test_trials_only_while_idle_and_on_power_are_not_offered_yet(
    glance: Glance,
) -> None:
    asked_for = ImprovementSetParams(only_idle_on_power=True, request_id="r1")
    found = refused(glance.set(asked_for), "bad_request")
    assert "idle and on power is not built yet" in found.message.text
    off = ImprovementSetParams(only_idle_on_power=False, request_id="r2")
    assert glance.set(off) == {"at_pos": 0}


def test_a_bench_with_no_book_yet_reads_as_no_experiments(glance: Glance) -> None:
    kit = glance.kit
    link = linked(
        kit.store.parent,
        kit.bench.clock,
        dataclasses.replace(
            kit.improvement_parts(),
            read=lambda: dataclasses.replace(kit.read(), ledger=None),
        ),
    )
    found = run(improvement_get(link.context, ImprovementGetParams()))
    assert isinstance(found, ImprovementGetReturns), found
    assert (found.limits.held_out_used, found.limits.machine_hours_used) == (0, 0)
    assert found.active == kit.active
