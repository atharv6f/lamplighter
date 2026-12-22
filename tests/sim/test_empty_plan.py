"""With no fault planned, the wrappers that count calls and play faults change nothing.

Each crash point is a wrapper that counts a call, and the tools' and the
checks' faults are played by a wrapper too. With an empty plan, a
stretch's run with every one of them on must give the same lines as its
run with none. The model stand-in's own faults are the stand-in's, not
a wrapper's, and stay.
"""

import shutil
from collections.abc import Callable
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import pytest

from lamplighter.adapters.telegram import KeepImage
from lamplighter.ports import Clock, Secret
from tests.service_table.counted_telegram import RowTelegram
from tests.sim import service_parts
from tests.sim.digest import first_difference, run_lines
from tests.sim.made_up_stretches import new_root
from tests.sim.outside import new_outside
from tests.sim.simulate import run_calm
from tests.sim.stretch import Stretch, draw_stretch

# A drawn stretch with Telegram, the terminal, tools, jobs and their
# checks, whose calm run is one of the shortest.
SEED = 0


def test_an_empty_plan_changes_no_line(monkeypatch: pytest.MonkeyPatch) -> None:
    stretch = draw_stretch(SEED)
    # Both runs in the same folder, as its path is hashed into the
    # requests' events.
    base = new_root()
    try:
        wrapped, counted = _calm_run(stretch, base / "run")
        _without_wrappers(monkeypatch)
        bare, counted_bare = _calm_run(stretch, base / "run")
    finally:
        shutil.rmtree(base)
    # The bare run must count no write, or a store's wrapper was left on.
    assert counted > 0
    assert counted_bare == 0
    assert wrapped == bare, first_difference(wrapped, bare)


def _calm_run(stretch: Stretch, root: Path) -> tuple[list[str], int]:
    # The run's lines, and the writes it counted as crash points.
    root.mkdir()
    try:
        outside = new_outside(stretch, root)
        run_calm(outside)
        return run_lines(outside), len(outside.passed)
    finally:
        shutil.rmtree(root)


def _without_wrappers(monkeypatch: pytest.MonkeyPatch) -> None:
    # Every counting wrapper the parts are built with gives back what it
    # wraps, so a new one is left out with no change here. Telegram's still
    # gives the row each send is for, which is the outside's, not a count.
    for name in vars(service_parts):
        if name.startswith("Counted"):
            monkeypatch.setattr(service_parts, name, _what_it_wraps)
    monkeypatch.setattr(service_parts, "CountedTelegram", _row_telegram)
    monkeypatch.setattr(service_parts, "LyingTools", _what_it_wraps)
    monkeypatch.setattr(service_parts, "FailingCheck", _what_it_wraps)


def _what_it_wraps(inner: object, *rest: object) -> object:
    del rest
    return inner


def _row_telegram(
    token: Secret,
    owner_id: int,
    zone: Callable[[], ZoneInfo],
    clock: Clock,
    keep_image: KeepImage,
    transport: httpx.AsyncBaseTransport,
    counter: object,
) -> RowTelegram:
    del counter
    return RowTelegram(token, owner_id, zone, clock, keep_image, transport)
