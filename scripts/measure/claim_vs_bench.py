"""Sets the claim check's verdict on each trial of a bench run set beside Harbor's.

    uv run python -m scripts.measure.claim_vs_bench
    uv run python -m scripts.measure.claim_vs_bench RUN_SET

With no argument it lists the run sets whose job folders the bench keeps.
With one, it reads each finished trial of that run set: Harbor's result,
and the run in the trial's own store. A run saved by this layer's code
holds its verdict, and it is read; an older run is judged now by the
claim check, from its changes in the trial's ledger. Each store is read
from a copy in a new temporary folder, since opening a store brings it to
the newest layout. No model is called and nothing is written in the bench.

Rule: the count of each pair of the claim check's verdict and Harbor's is
written down, and each trial Harbor failed and the claim check passed is
named. Nothing is built on it.
"""

import asyncio
import shutil
import sys
import tempfile
from collections import Counter
from collections.abc import Sequence
from pathlib import Path

from lamplighter.adapters import SystemClock
from lamplighter.adapters.sqlite import (
    SqliteEffectLedger,
    SqliteEventLog,
    open_database,
)
from lamplighter.app.bench_settings import load_bench_settings
from lamplighter.app.bench_trial import SESSION
from lamplighter.app.main import BENCH, harbor_jobs
from lamplighter.core import UPCASTERS
from lamplighter.core.claim_check import claim_check
from lamplighter.core.run_changes import changes_of_replies
from lamplighter.ports import (
    RUN_STARTED,
    CheckVerdict,
    Effect,
    Event,
    Failure,
    JobResult,
    TrialFacts,
    from_stored,
)
from scripts.measure.store_reading import MOST_RECORD_BYTES
from scripts.measure.verdict import judged


def bench_folder() -> Path:
    """Give the bench's folder, as `bench/bench.toml` names it."""
    settings = load_bench_settings(BENCH / "bench.toml", Path.home())
    if isinstance(settings, Failure):
        raise SystemExit(settings.message)
    return Path(settings.dir)


def copied_store(store: Path, into: Path) -> Path:
    """Copy the store's database files into `into`, and give the copy's folder."""
    into.mkdir()
    for path in store.glob("state.db*"):
        shutil.copy2(path, into / path.name)
    return into


def claim_outcome(store: Path) -> str:
    """Give the claim check's outcome on the store's last run of the trial."""
    connection = open_database(store / "state.db", 5.0)
    if isinstance(connection, Failure):
        return f"unreadable ({connection.message})"
    try:
        log = SqliteEventLog(connection, UPCASTERS, MOST_RECORD_BYTES)
        events = asyncio.run(log.read(SESSION, 0))
        ledger = SqliteEffectLedger(connection, SystemClock(), MOST_RECORD_BYTES)
        effects = asyncio.run(ledger.effects_of(SESSION))
    finally:
        connection.close()
    if isinstance(events, Failure) or isinstance(effects, Failure):
        return "unreadable"
    return _outcome(events, effects)


def _outcome(events: Sequence[Event], effects: Sequence[Effect]) -> str:
    starts = [event for event in events if event.type == RUN_STARTED]
    if not starts:
        return "no run"
    run_id = starts[-1].run_id
    run = [event for event in events if event.run_id == run_id]
    saved = [event for event in run if event.type == "check_verdict"]
    if saved:
        return from_stored(CheckVerdict, saved[-1].payload).outcome
    replies = {event.seq for event in run if event.type == "model_response"}
    changes = changes_of_replies(replies, effects)
    # The claim check judges by the changes alone, so the reads are left out.
    result = JobResult(SESSION, run_id or "", "", changes, (), None, 0)
    return claim_check(result).outcome


def trials_of(run_set: str) -> list[TrialFacts]:
    """Give the facts of each finished trial of the run set, as the bench reads them."""
    found = asyncio.run(harbor_jobs(bench_folder()).trials(run_set))
    if isinstance(found, Failure):
        raise SystemExit(found.message)
    return list(found)


def main() -> int:
    """List the run sets, or set each trial's two verdicts side by side."""
    if len(sys.argv) != 2:
        jobs = bench_folder() / "jobs"
        names = sorted(p.name for p in jobs.iterdir()) if jobs.is_dir() else []
        print("Run sets with job folders:", ", ".join(names) or "none")
        return 0
    pairs: Counter[tuple[str, str]] = Counter()
    missed: list[str] = []
    root = Path(tempfile.mkdtemp())
    try:
        for number, facts in enumerate(trials_of(sys.argv[1])):
            store = Path(facts.folder) / "harness" / "store"
            if not (store / "state.db").is_file():
                outcome = "no store"
            else:
                outcome = claim_outcome(copied_store(store, root / str(number)))
            pairs[(outcome, facts.check)] += 1
            if outcome == "pass" and facts.check == "failed":
                missed.append(f"{facts.task} ({Path(facts.folder).name})")
    finally:
        shutil.rmtree(root)
    shown = ", ".join(
        f"claim {c} / Harbor {h}: {n}" for (c, h), n in sorted(pairs.items())
    )
    saw = f"{shown}. Harbor failed, claim check passed: {missed or 'none'}"
    rule = "each pair counted; each trial Harbor failed and the claim passed named"
    return judged("The claim check against the bench", saw, rule, bool(pairs))


if __name__ == "__main__":
    raise SystemExit(main())
