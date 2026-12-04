"""No part a process was built with is held by the next one, but the outside world's.

A killed process's parts must not reach the next: on the Mac, a death
leaves nothing in memory, and a part kept across a kill in the simulation
would carry what the real service loses. The world outside, Telegram's
servers, the model's answers, the tools' world and the folder, outlives
every process, as it does on the Mac.

Each process's reach is walked from what it was built with, through
every module, class and container on the way, so a part a process left
in a module's cache or on a class is reached by every later process
too. What existed before the run, such as a module's constant, and what
cannot change are shared by every process, as by every program. Every
process's parts are kept alive by the run, so no id is freed and given
to a new object, and the parts are told apart with `is`, by id.
"""

import asyncio
import gc
import sqlite3
import sys
from collections import deque
from collections.abc import Iterable
from pathlib import Path
from types import ModuleType

from tests.faults.plan import Fault, FaultPlan
from tests.sim.made_up_stretches import asking
from tests.sim.outside import Outside, new_outside
from tests.sim.simulate import run_calm, simulate, stretch_problems

# The packages whose objects are the service's parts or the simulation's.
_OURS = ("lamplighter", "tests")
# The kinds of object that hold others for a while and may gain one later:
# a walk goes through them even when they existed before the run.
_HOLDERS = (dict, list, set, deque, ModuleType, type)
# The kinds of object a part is, besides the service's own: a store's
# connection, and asyncio's objects, which are bound to one loop.
_ALSO_PARTS = (
    sqlite3.Connection,
    asyncio.AbstractEventLoop,
    asyncio.Future,
    asyncio.Lock,
    asyncio.Event,
    asyncio.Condition,
    asyncio.Semaphore,
    asyncio.Queue,
)


def _reach(
    roots: Iterable[object], stop: set[int], through: tuple[type, ...]
) -> dict[int, object]:
    # Every object reachable from `roots`, by id. A walk stops at an object
    # in `stop` unless it is of a kind in `through`.
    seen: dict[int, object] = {}
    todo = list(roots)
    while todo:
        item = todo.pop()
        if id(item) in seen or (id(item) in stop and not isinstance(item, through)):
            continue
        seen[id(item)] = item
        todo.extend(gc.get_referents(item))
    return seen


def _before() -> dict[int, object]:
    # Everything the modules reach now, before the run's processes.
    modules = [module for module in list(sys.modules.values()) if module]
    return _reach(modules, set(), ())


def _is_part(item: object) -> bool:
    if isinstance(item, _ALSO_PARTS):
        return True
    ours = type(item).__module__.split(".")[0] in _OURS
    # A record that cannot change is safe to share.
    params: object = getattr(type(item), "__dataclass_params__", None)
    frozen = bool(getattr(params, "frozen", False))
    return ours and not frozen and not isinstance(item, type)


def _parts_of_each(outside: Outside, before: set[int]) -> list[dict[int, object]]:
    # Each process's parts, without what the outside world holds. The
    # outside's walk stops at modules and classes, which are no one's, and
    # leaves out its own record of the parts.
    world = _reach([outside], before | {id(outside.held)}, ())
    stop = before | set(world)
    return [
        {
            key: item
            for key, item in _reach(held, stop, _HOLDERS).items()
            if key not in stop and _is_part(item)
        }
        for held in outside.held
    ]


def _held_twice(outside: Outside, before: set[int]) -> list[str]:
    each = _parts_of_each(outside, before)
    return sorted(
        {
            f"{type(item).__qualname__} of process {first + 1}"
            for first, parts in enumerate(each)
            for later in each[first + 1 :]
            for key, item in parts.items()
            if key in later
        }
    )


def test_no_part_of_a_killed_process_is_held_by_the_next(root: Path) -> None:
    # Before any process, so a part one leaves in a module is not kept.
    kept = _before()
    stretch = asking([("telegram", "book", "yes"), ("terminal", "post", "yes")])
    calm = new_outside(stretch, root / "calm")
    run_calm(calm)
    calls = [passed.call for passed in calm.passed]
    # Two kills, a third and two thirds of the way through, so three
    # processes each build their parts and do work.
    numbers = (len(calls) // 3, 2 * len(calls) // 3)
    kills = tuple(Fault("kill", n, "after", calls[n - 1], 60.0) for n in numbers)
    outside = new_outside(stretch, root / "killed")
    simulate(outside, FaultPlan(1, kills))
    assert stretch_problems(outside) == []
    assert outside.endings == ["killed", "killed", "quiet"]
    # The check sees the parts: each process's loop, stores, Telegram and
    # model are among them.
    seen = {"VirtualLoop", "SqliteEventLog", "CountedTelegram", "ModelByRequest"}
    for parts in _parts_of_each(outside, set(kept)):
        assert seen <= {type(item).__qualname__ for item in parts.values()}
    assert _held_twice(outside, set(kept)) == []
