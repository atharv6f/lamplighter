"""The `screen forget HASH`: remove an adapter that no config in use needs.

An adapter keeps a faint trace of the sessions it was trained on, so
forgetting a session fully means a new job without it and this command
on the old adapter. It refuses while anything that may still run names
the adapter, and says which older config it leaves running unscreened.
"""

import os
import shutil
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO, cast

from lamplighter.adapters import flush_folder
from lamplighter.ports import (
    CandidateRow,
    ConfigStore,
    ExperimentLedger,
    Failure,
    JsonObject,
    RolloutLedger,
    RolloutRow,
    RolloutState,
    ScreenFitRow,
    ScreenTestRow,
    is_hash,
    rollout_state,
)

_SOURCE = "screen forget"


@dataclass(frozen=True, slots=True)
class ForgetParts:
    """What a forget reads: the rollout and its configs, and the bench's ledger."""

    home: Path
    rollout: RolloutLedger
    configs: ConfigStore
    ledger: ExperimentLedger
    out: TextIO


async def forget_adapter(adapter: str, parts: ForgetParts) -> Failure | None:
    """Remove the adapter's folder, unless a config in use or an untested job needs it.

    A config in use is the active one, the candidate in rollout, the one a
    revert makes active, and any candidate not out of use that has never
    been active. A config that was active before and names the adapter is
    printed: a revert to it by hand would run unscreened.
    """
    if not is_hash(adapter):
        return _refused("An adapter is named by its hash, 64 lowercase hex characters.")
    rows = await parts.rollout.rows()
    if isinstance(rows, Failure):
        return rows
    state = rollout_state(rows)
    in_use = _in_use(state, rows)
    refused = await _needed(in_use, adapter, parts)
    if refused is not None:
        return refused
    older = await _naming(
        [config for config in state.history if config not in in_use], adapter, parts
    )
    if isinstance(older, Failure):
        return older
    removed = _remove(parts.home / "adapters", adapter)
    if removed is not None:
        return removed
    for config in older:
        print(
            f"The config {config} names this adapter, so a revert to it would run"
            " unscreened.",
            file=parts.out,
        )
    return None


async def _needed(
    in_use: dict[str, str], adapter: str, parts: ForgetParts
) -> Failure | None:
    # Why the adapter may not go: a config in use names it, or it is a fit
    # of a job whose test has not chosen yet.
    for config, why in in_use.items():
        named = await _names(parts.configs, config, adapter)
        if isinstance(named, Failure):
            return named
        if named:
            return _refused(f"The adapter {adapter} is named by {why}, {config}.")
    return await _untested_job(parts.ledger, adapter)


async def _naming(
    configs: Sequence[str], adapter: str, parts: ForgetParts
) -> list[str] | Failure:
    found: list[str] = []
    for config in configs:
        named = await _names(parts.configs, config, adapter)
        if isinstance(named, Failure):
            return named
        if named:
            found.append(config)
    return found


def _in_use(state: RolloutState, rows: Sequence[RolloutRow]) -> dict[str, str]:
    # Each config that may still run, with what makes it so. The first
    # reason given for a config is the one kept.
    found: dict[str, str] = {}
    named: list[tuple[str | None, str]] = [
        (state.active, "the active config"),
        (None if state.rollout is None else state.rollout.candidate, "the candidate"),
        (state.revert_to, "the config a revert makes active"),
    ]
    # A candidate that was promoted stays out of `out_of_use` for good, for
    # the runs already on it. Once replaced, only a revert can bring it
    # back, so it is one of the older configs, printed rather than refused.
    named += [
        (row.body.candidate, "a candidate not out of use")
        for row in rows
        if isinstance(row, CandidateRow)
        and row.body.candidate not in state.out_of_use
        and row.body.candidate not in state.history
    ]
    for config, why in named:
        if config is not None:
            found.setdefault(config, why)
    return found


async def _names(configs: ConfigStore, config: str, adapter: str) -> bool | Failure:
    record = await configs.get(config)
    if isinstance(record, Failure):
        return record
    # A record holds `[screen]` only when it is not the default, which
    # names no adapter.
    settings = record.get("settings")
    screen = settings.get("screen") if isinstance(settings, dict) else None
    if not isinstance(screen, dict):
        return False
    return cast(JsonObject, screen).get("adapter_sha256") == adapter


async def _untested_job(ledger: ExperimentLedger, adapter: str) -> Failure | None:
    rows = await ledger.rows()
    if isinstance(rows, Failure):
        return rows
    tested = {r.experiment for r in rows if isinstance(r, ScreenTestRow)}
    untested = (
        row.experiment
        for row in rows
        if isinstance(row, ScreenFitRow)
        and row.body.adapter_sha256 == adapter
        and row.experiment not in tested
    )
    job = next(untested, None)
    if job is None:
        return None
    return _refused(
        f"The adapter {adapter} is a fit of the job {job}, which has no test yet."
    )


def _remove(adapters: Path, adapter: str) -> Failure | None:
    # Renamed first, so a kill part way leaves a `.tmp` folder, never an
    # adapter with some of its files gone; the next forget of it ends the
    # delete, and so does the next sweep.
    kept = adapters / adapter
    going = adapters / f"{adapter}.tmp"
    ended = going.is_dir() and not going.is_symlink()
    if ended:
        shutil.rmtree(going)
    if not kept.is_dir() or kept.is_symlink():
        return None if ended else _refused(f"No adapter {adapter} is kept.")
    os.rename(kept, going)
    flush_folder(adapters)
    shutil.rmtree(going)
    return None


def _refused(message: str) -> Failure:
    return Failure(kind="invalid_input", effect="none", message=message, source=_SOURCE)
