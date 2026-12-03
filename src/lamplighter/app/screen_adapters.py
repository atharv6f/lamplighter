"""The `screen adapters` list: each kept adapter, its test and its newest decision."""

import hashlib
import json
import tomllib
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO, cast

from lamplighter.app.bench_run import STORED_ENDING
from lamplighter.app.dataset_folder import MANIFEST
from lamplighter.bench import GateOutcome
from lamplighter.ports import (
    DecisionRow,
    ExperimentLedger,
    Failure,
    LedgerRow,
    PlanRow,
    ScreenTestRow,
    SettingsFile,
    canonical_json,
    is_hash,
)

# How a person reads `pass_mark_met`.
_PASS_MARK: dict[bool | None, str] = {True: "met", False: "not met", None: "not tested"}
# The gate's outcomes, by their text in a decision row.
_OUTCOMES: dict[str, GateOutcome] = {
    "keep": "keep",
    "reject": "reject",
    "inconclusive": "inconclusive",
}


@dataclass(frozen=True, slots=True)
class KeptAdapter:
    """One adapter folder: what its manifest says, its test and its decision.

    `base`, `job` and `dataset` are None when the manifest does not name
    them. `pass_mark_met` says whether the adapter met the pass mark, for
    the one fit of a job its `test` row chose, and is None for every
    other: no test read those, so they neither met it nor missed it.
    `bench_decision` is the outcome of the newest decision on the
    held-out set whose candidate's `[screen]` is on and names this
    adapter while the baseline's does not, or None when no decision does.
    """

    adapter: str
    base: str | None
    job: str | None
    dataset: str | None
    stale: bool
    pass_mark_met: bool | None
    bench_decision: GateOutcome | None


async def kept_adapters(
    home: Path, ledger: ExperimentLedger
) -> tuple[KeptAdapter, ...] | Failure:
    """Give each adapter kept under `home`, in the order of its hash."""
    rows = await ledger.rows()
    if isinstance(rows, Failure):
        return rows
    met = _met(rows)
    decided = _decided(rows)
    folder = home / "adapters"
    names = sorted(p.name for p in folder.iterdir()) if folder.is_dir() else []
    found: list[KeptAdapter] = []
    # A `.tmp` folder is one a forget or a fit left, and no adapter.
    for name in (n for n in names if is_hash(n)):
        manifest = _manifest(folder / name / MANIFEST)
        found.append(
            KeptAdapter(
                adapter=name,
                base=_text(manifest, "base"),
                job=_text(manifest, "job"),
                dataset=_text(manifest, "dataset"),
                stale=manifest.get("stale") is True,
                pass_mark_met=met.get(name),
                bench_decision=decided.get(name),
            )
        )
    return tuple(found)


def print_adapters(adapters: Sequence[KeptAdapter], out: TextIO) -> None:
    """Print one line per adapter, for a person to read."""
    if not adapters:
        print("No adapter is kept.", file=out)
    for kept in adapters:
        met = _PASS_MARK[kept.pass_mark_met]
        print(
            f"{kept.adapter}  base {kept.base}  job {kept.job}"
            f"  dataset {kept.dataset}  {'stale' if kept.stale else 'fresh'}"
            f"  pass mark {met}  bench {kept.bench_decision or 'none'}",
            file=out,
        )


def print_adapters_json(adapters: Sequence[KeptAdapter], out: TextIO) -> None:
    """Print one JSON object a line per adapter, for a program to read."""
    for kept in adapters:
        print(canonical_json(kept), file=out)


def _met(rows: Sequence[LedgerRow]) -> dict[str, bool]:
    # Only one test is ever written for a job, and it names the fit it chose.
    return {
        row.body.adapter_sha256: row.body.pass_mark_met
        for row in rows
        if isinstance(row, ScreenTestRow)
    }


def _decided(rows: Sequence[LedgerRow]) -> dict[str, GateOutcome]:
    plans = {row.experiment: row for row in rows if isinstance(row, PlanRow)}
    held_out = [
        (plans[row.experiment], row)
        for row in rows
        if isinstance(row, DecisionRow)
        and row.experiment in plans
        and plans[row.experiment].body.split == "held_out"
    ]
    found: dict[str, GateOutcome] = {}
    # In the ledger's order, so a newer decision takes the adapter's place.
    for plan, row in held_out:
        adapter = _screened_by(plan.body.candidate)
        outcome = _OUTCOMES.get(str(row.body.decision.get("outcome")))
        # When the baseline runs the same adapter, the decision is about
        # some other change, and says nothing of the adapter.
        same = adapter == _screened_by(plan.body.baseline)
        if adapter is not None and outcome is not None and not same:
            found[adapter] = outcome
    return found


def _screened_by(side: SettingsFile) -> str | None:
    # The adapter a side's `[screen]` names while on. A file changed since
    # the plan, or gone, says nothing about what ran, so it names none.
    path = Path(side.path)
    try:
        data = path.read_bytes()
    except OSError:
        return None
    if hashlib.sha256(data).hexdigest() != side.sha256:
        return None
    screen = _screen_table(data, path.name.endswith(STORED_ENDING))
    if screen.get("enabled") is not True:
        return None
    adapter = screen.get("adapter_sha256")
    return adapter if isinstance(adapter, str) else None


def _screen_table(data: bytes, stored: bool) -> dict[str, object]:
    # A stored config keeps its settings under `settings`, and holds
    # `[screen]` only when it is not the default, which is off.
    try:
        plain: object = json.loads(data) if stored else tomllib.loads(data.decode())
    except ValueError:
        return {}
    if stored:
        plain = (
            cast(dict[str, object], plain).get("settings")
            if isinstance(plain, dict)
            else None
        )
    screen = (
        cast(dict[str, object], plain).get("screen")
        if isinstance(plain, dict)
        else None
    )
    return cast(dict[str, object], screen) if isinstance(screen, dict) else {}


def _manifest(path: Path) -> dict[str, object]:
    # Outside the hashed folder, so read as data that may be missing.
    try:
        plain: object = json.loads(path.read_text())
    except (OSError, ValueError):
        return {}
    return cast(dict[str, object], plain) if isinstance(plain, dict) else {}


def _text(manifest: dict[str, object], key: str) -> str | None:
    value = manifest.get(key)
    return value if isinstance(value, str) else None
