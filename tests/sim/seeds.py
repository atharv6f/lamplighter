"""A drawn stretch played with its drawn plan, and the plan kept when a run fails.

A kill names the call the calm run made at its write. A drawn plan's names
hold only up to its first kill met, which moves every later write's
number, so a drawn run does not check them. A saved plan carries the
names its own run met, so playing it again must meet the same: a kill
that meets another call, or is never met, is a stale plan, from code
that has moved on.
"""

import shutil
from collections.abc import Iterable
from dataclasses import dataclass, replace
from pathlib import Path

from tests.faults.plan import FaultPlan, draw_plan, plan_json
from tests.sim.found import NEW, read_found, save_found
from tests.sim.made_up_stretches import new_root
from tests.sim.outside import Outside, new_outside
from tests.sim.shrink import shrink
from tests.sim.simulate import run_calm, simulate, stretch_problems
from tests.sim.stretch import Stretch, draw_stretch

# Each try of a shrink plays the whole stretch again, which takes minutes
# for a long stretch. A shrink to the end may need a try for each fault on
# each pass, up to 210 for a plan of twenty faults, which would run the
# simulation job past its hour, to be ended as hung with no report. So a
# shrink stops after this many tries, and the seed fails in time with the
# smallest failing plan found.
SHRINK_TRIES = 6


@dataclass(frozen=True, slots=True)
class Played:
    """What one run of a stretch and plan broke, and its plan named as the run met it.

    `stale` holds a line for each kill that met another call than its
    name, or was never met. `as_met` leaves out the kills never met.
    """

    problems: list[str]
    as_met: FaultPlan
    stale: list[str]


def play(stretch: Stretch, plan: FaultPlan) -> Played:
    """Play `stretch` with `plan` in a new store, and give what it broke."""
    root = new_root()
    try:
        outside = new_outside(stretch, root)
        simulate(outside, plan)
        return Played(
            stretch_problems(outside), _as_met(plan, outside), _stale(plan, outside)
        )
    finally:
        shutil.rmtree(root)


def calm_points(stretch: Stretch) -> tuple[list[str], list[str]]:
    """Play `stretch` with no fault; give what it broke and the call at each write."""
    root = new_root()
    try:
        outside = new_outside(stretch, root)
        run_calm(outside)
        return stretch_problems(outside), [passed.call for passed in outside.passed]
    finally:
        shutil.rmtree(root)


def seed_failure(seed: int) -> str | None:
    """Play the seed's stretch calm, then with its drawn plan, and say how it failed.

    On a failure the plan is shrunk to the faults the failure needs, in at
    most `SHRINK_TRIES` plays, and saved with its stretch in the folder of
    new finds. The report gives, in order, the seed, the first rule broken,
    the plan saved, and the commands that play it again.
    """
    stretch = draw_stretch(seed)
    problems, points = calm_points(stretch)
    first = Played(problems, FaultPlan(seed, ()), [])
    if not problems:
        first = play(stretch, draw_plan(seed, stretch, points))
    if not first.problems:
        return None
    shrunk = shrink(
        first.as_met, lambda fewer: bool(play(stretch, fewer).problems), SHRINK_TRIES
    )
    played = play(stretch, shrunk)
    # A shrunk plan that passes when played once more is not kept: the run
    # is then not the same each time, and the whole plan shows more.
    kept = played if played.problems else first
    # Every problem's line is led by its rule's name in the code.
    rule = kept.problems[0].split(":", 1)[0]
    path = save_found(NEW, stretch, kept.as_met, rule)
    return "\n".join(
        [
            f"seed {seed}",
            f"first rule broken: {kept.problems[0]}",
            f"plan saved in {path}:",
            plan_json(kept.as_met),
            f"uv run pytest -m sim tests/sim/test_stretches.py --seed {seed}",
            f"uv run pytest tests/sim/test_stretches.py --plan {path}",
        ]
    )


def saved_failures(paths: Iterable[Path]) -> list[str]:
    """Play each saved stretch and plan, and give a line for each thing it broke.

    A file that no longer reads, or whose kills meet other calls, fails
    with the reason, so a plan the code has moved on from is never played
    as another stretch.
    """
    wrong: list[str] = []
    for path in sorted(paths):
        try:
            stretch, plan = read_found(path.read_text())
        except ValueError as error:
            wrong.append(f"{path.name}: does not read: {error}")
            continue
        played = play(stretch, plan)
        wrong += [f"{path.name}: {line}" for line in played.stale + played.problems]
    return wrong


def _as_met(plan: FaultPlan, outside: Outside) -> FaultPlan:
    # Each kill met is named by the call its run made at its write. A kill
    # never met did nothing in its run, so it is left out.
    named = {kill: _met_call(kill.at, outside) for kill in outside.kills_met}
    faults = tuple(
        replace(fault, target=named[fault]) if fault in named else fault
        for fault in plan.faults
        if fault.kind != "kill" or fault in named
    )
    return FaultPlan(plan.seed, faults)


def _stale(plan: FaultPlan, outside: Outside) -> list[str]:
    met = [
        f"stale plan: the kill at write {int(kill.at)} names {kill.target},"
        f" and the run met {_met_call(kill.at, outside)} there"
        for kill in outside.kills_met
        if kill.target != _met_call(kill.at, outside)
    ]
    never = [
        f"stale plan: the kill at write {int(fault.at)} was never met"
        for fault in plan.faults
        if fault.kind == "kill" and fault not in outside.kills_met
    ]
    return met + never


def _met_call(at: float, outside: Outside) -> str:
    return outside.passed[int(at) - 1].call
