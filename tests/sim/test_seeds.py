"""Playing a stretch and plan, the stale-plan check, and what a failing seed keeps."""

from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path

import pytest

from tests.faults.plan import Fault, FaultPlan, plan_json
from tests.sim import seeds
from tests.sim.found import found_json, read_found
from tests.sim.made_up_stretches import asking
from tests.sim.outside import Outside
from tests.sim.seeds import Played, calm_points, play, saved_failures, seed_failure
from tests.sim.stretch import Stretch

_STRETCH = asking([("telegram", "book", "yes")])
# A kill's wait before the next start.
_DELAY_S = 60.0


def _kill(at: int, target: str) -> FaultPlan:
    return FaultPlan(1, (Fault("kill", at, "after", target, _DELAY_S),))


@pytest.fixture(scope="module")
def calls() -> list[str]:
    problems, points = calm_points(_STRETCH)
    assert problems == []
    return points


def test_a_kill_that_meets_the_call_it_names_is_kept_as_it_is(
    calls: list[str],
) -> None:
    plan = _kill(3, calls[2])
    assert play(_STRETCH, plan) == Played([], plan, [])


def test_a_kill_that_meets_another_call_is_a_stale_plan(calls: list[str]) -> None:
    played = play(_STRETCH, _kill(3, "outbox.made_up"))
    assert played.stale == [
        "stale plan: the kill at write 3 names outbox.made_up,"
        f" and the run met {calls[2]} there"
    ]
    # The plan as the run met it names the call the kill met.
    assert played.as_met == _kill(3, calls[2])


def test_a_kill_never_met_is_a_stale_plan_and_left_out_of_it() -> None:
    played = play(_STRETCH, _kill(10_000, "outbox.made_up"))
    assert played == Played(
        [], FaultPlan(1, ()), ["stale plan: the kill at write 10000 was never met"]
    )


def _save(folder: Path, name: str, stretch: Stretch, plan: FaultPlan) -> None:
    (folder / name).write_text(found_json(stretch, plan))


def test_a_saved_plan_fails_when_stale_or_unreadable(
    tmp_path: Path, calls: list[str]
) -> None:
    _save(tmp_path, "1-kept.json", _STRETCH, _kill(3, calls[2]))
    _save(tmp_path, "2-stale.json", _STRETCH, _kill(3, "outbox.made_up"))
    (tmp_path / "3-old.json").write_text('{"stretch": {}}')
    assert saved_failures(tmp_path.glob("*.json")) == [
        "2-stale.json: stale plan: the kill at write 3 names outbox.made_up,"
        f" and the run met {calls[2]} there",
        "3-old.json: does not read: fields ['stretch'], where ['plan', 'stretch']"
        " belong",
    ]


def test_a_saved_plan_fails_with_each_rule_its_run_breaks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(outside: Outside) -> list[str]:
        return ["jobs_once: x"]

    monkeypatch.setattr(seeds, "stretch_problems", broken)
    _save(tmp_path, "1-jobs_once.json", _STRETCH, FaultPlan(1, ()))
    assert saved_failures([tmp_path / "1-jobs_once.json"]) == [
        "1-jobs_once.json: jobs_once: x"
    ]


# The seed of the made-up failing runs below, and its drawn plan: nine
# sleeps, of which the one at 400 seconds is the one the failure needs.
_SEED = 5
_DRAWN = FaultPlan(_SEED, tuple(Fault("sleep", 100.0 * n, size=60.0) for n in range(9)))
_NEEDED = _DRAWN.faults[4]
_PROBLEM = "jobs_once: occurrence o-1 ran twice"
_DRAWN_STRETCH = replace(_STRETCH, seed=_SEED)


def _as_met(plan: FaultPlan, run: int) -> FaultPlan:
    # Each run names its plan as met by its number, so a test sees which
    # run's plan is saved.
    met = tuple(replace(fault, target=f"met-{run}") for fault in plan.faults)
    return replace(plan, faults=met)


def _drawn_stretch(seed: int) -> Stretch:
    return _DRAWN_STRETCH


def _calm(stretch: Stretch) -> tuple[list[str], list[str]]:
    return [], ["store.write"]


def _drawn_plan(seed: int, stretch: Stretch, points: Sequence[str]) -> FaultPlan:
    return _DRAWN


@pytest.fixture
def new(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path / "new"
    monkeypatch.setattr(seeds, "NEW", folder)
    monkeypatch.setattr(seeds, "draw_stretch", _drawn_stretch)
    monkeypatch.setattr(seeds, "calm_points", _calm)
    monkeypatch.setattr(seeds, "draw_plan", _drawn_plan)
    return folder


def _played(problems: list[str], plan: FaultPlan, run: int) -> Played:
    return Played(problems, _as_met(plan, run), [])


def test_a_seed_that_breaks_no_rule_saves_nothing(
    new: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def passes(stretch: Stretch, plan: FaultPlan) -> Played:
        return _played([], plan, 1)

    monkeypatch.setattr(seeds, "play", passes)
    assert seed_failure(_SEED) is None
    assert not new.exists()


def test_a_failing_seed_saves_its_plan_shrunk_as_its_last_run_met_it(
    new: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runs: list[FaultPlan] = []

    def fails_with_needed(stretch: Stretch, plan: FaultPlan) -> Played:
        # Found by its time, since the plan shrunk is the one a run met.
        runs.append(plan)
        needed = any(fault.at == _NEEDED.at for fault in plan.faults)
        return _played([_PROBLEM] if needed else [], plan, len(runs))

    monkeypatch.setattr(seeds, "play", fails_with_needed)
    # Tries enough for the shrink to run to its end.
    monkeypatch.setattr(seeds, "SHRINK_TRIES", 100)
    report = seed_failure(_SEED)
    path = new / f"{_SEED}-jobs_once.json"
    # The last run plays the shrunk plan again, and names it as it met it.
    saved = _as_met(FaultPlan(_SEED, (_NEEDED,)), len(runs))
    assert read_found(path.read_text()) == (_DRAWN_STRETCH, saved)
    assert report == "\n".join(
        [
            f"seed {_SEED}",
            f"first rule broken: {_PROBLEM}",
            f"plan saved in {path}:",
            plan_json(saved),
            f"uv run pytest -m sim tests/sim/test_stretches.py --seed {_SEED}",
            f"uv run pytest tests/sim/test_stretches.py --plan {path}",
        ]
    )


def test_a_failing_seed_plays_its_shrink_at_most_its_tries(
    new: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Every run fails, so each try of the shrink takes out one more fault.
    # The plan is drawn and played once, shrunk in three tries, and the
    # plan after the third is played again and kept.
    runs: list[FaultPlan] = []

    def fails(stretch: Stretch, plan: FaultPlan) -> Played:
        runs.append(plan)
        return _played([_PROBLEM], plan, len(runs))

    monkeypatch.setattr(seeds, "play", fails)
    monkeypatch.setattr(seeds, "SHRINK_TRIES", 3)
    assert seed_failure(_SEED) is not None
    assert len(runs) == 1 + 3 + 1
    saved = read_found((new / f"{_SEED}-jobs_once.json").read_text())
    assert saved == (_DRAWN_STRETCH, _as_met(FaultPlan(_SEED, _DRAWN.faults[3:]), 5))


def test_a_seed_whose_calm_run_fails_saves_the_empty_plan(
    new: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calm = ["went_quiet: work was left at the deadline"]

    def calm_fails(stretch: Stretch) -> tuple[list[str], list[str]]:
        return calm, []

    def fails(stretch: Stretch, plan: FaultPlan) -> Played:
        return _played(calm, plan, 1)

    def not_drawn(seed: int, stretch: Stretch, points: Sequence[str]) -> FaultPlan:
        raise AssertionError("a plan drawn over a calm run that failed")

    monkeypatch.setattr(seeds, "calm_points", calm_fails)
    monkeypatch.setattr(seeds, "draw_plan", not_drawn)
    monkeypatch.setattr(seeds, "play", fails)
    assert seed_failure(_SEED) is not None
    saved = read_found((new / f"{_SEED}-went_quiet.json").read_text())
    assert saved == (_DRAWN_STRETCH, FaultPlan(_SEED, ()))


def test_a_shrunk_plan_that_passes_when_played_again_is_not_kept(
    new: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Only the first two runs fail, so the shrink takes out the first fault
    # and then no more, and the shrunk plan passes when played again: the
    # run is not the same each time, and the plan kept is the whole one.
    runs: list[FaultPlan] = []

    def first_two_fail(stretch: Stretch, plan: FaultPlan) -> Played:
        runs.append(plan)
        return _played([_PROBLEM] if len(runs) <= 2 else [], plan, len(runs))

    monkeypatch.setattr(seeds, "play", first_two_fail)
    assert seed_failure(_SEED) is not None
    saved = read_found((new / f"{_SEED}-jobs_once.json").read_text())
    # The first run's plan, as that run met it.
    assert saved == (_DRAWN_STRETCH, _as_met(_DRAWN, 1))
