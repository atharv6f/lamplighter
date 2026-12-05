"""The screen's facts a gate pass of a change to `[screen]` keeps, read for `loop try`.

They are copied from where each is kept: the candidate's `[screen]` from
its stored record, the test and the decisions from the bench's ledger,
and the screen's counts from the candidate side's trial records.
"""

from collections.abc import Sequence

from lamplighter.app.config import Place, ScreenSettings
from lamplighter.app.config_record import config_from_record
from lamplighter.bench import GateDecision, read_record
from lamplighter.ports import (
    BenchJobs,
    ConfigStore,
    DecisionFacts,
    DecisionRow,
    Failure,
    GateScreen,
    LedgerRow,
    RunSetRow,
    ScreenOutcomes,
    ScreenTestFacts,
    ScreenTestRow,
    ScreenValues,
    from_stored,
    screen_test_fault,
)

SOURCE = "loop try"


async def gate_screen(
    configs: ConfigStore,
    place: Place,
    jobs: BenchJobs,
    ledger: Sequence[LedgerRow],
    candidate: str,
    experiments: tuple[str, str],
) -> GateScreen | Failure:
    """Give the facts of the candidate's screen and its dev and held-out experiments.

    `experiments` are the names of the dev experiment and the held-out
    one, each decided already. A failure is of a store, or of a candidate
    record this place cannot run.
    """
    screen = await _candidate_screen(configs, place, candidate)
    if isinstance(screen, Failure):
        return screen
    values = _values(screen)
    counts = await _candidate_counts(jobs, ledger, experiments)
    if isinstance(counts, Failure):
        return counts
    dev, held_out = experiments
    return GateScreen(
        enabled=screen.enabled,
        values=values,
        test=_test_of(ledger, values.adapter_sha256),
        dev=decision_facts(ledger, dev),
        held_out=decision_facts(ledger, held_out),
        counts=counts,
    )


async def untested_screen_fault(
    configs: ConfigStore, place: Place, ledger: Sequence[LedgerRow], candidate: str
) -> str | None:
    """Say why the candidate's screen cannot pass whatever its trials show, or None.

    A screen turned on needs a test that met its pass mark with its own
    values. A failure to read the candidate's record is said too.
    """
    screen = await _candidate_screen(configs, place, candidate)
    if isinstance(screen, Failure):
        return screen.message
    if not screen.enabled:
        return None
    values = _values(screen)
    return screen_test_fault(values, _test_of(ledger, values.adapter_sha256))


async def _candidate_screen(
    configs: ConfigStore, place: Place, candidate: str
) -> ScreenSettings | Failure:
    record = await configs.get(candidate)
    if isinstance(record, Failure):
        return record
    try:
        return config_from_record(record, place).screen
    except ValueError as error:
        return Failure("invalid_input", "none", str(error), SOURCE)


def _values(screen: ScreenSettings) -> ScreenValues:
    return ScreenValues(
        weights_sha256=screen.weights_sha256,
        adapter_sha256=screen.adapter_sha256,
        yes_token_id=screen.yes_token_id,
        threshold_ppm=screen.threshold_ppm,
    )


def decision_facts(ledger: Sequence[LedgerRow], experiment: str) -> DecisionFacts:
    """Give why the experiment's decision came out as it did, and its cost guard.

    The decision must be in the ledger. A gate that stopped before its test
    read no guard, so its guard did not pass.
    """
    row = next(
        r for r in ledger if isinstance(r, DecisionRow) and r.experiment == experiment
    )
    decided = from_stored(GateDecision, row.body.decision)
    guards = decided.guards
    return DecisionFacts(
        why=decided.why,
        cost_guard_passed=bool(guards) and all(g.passed for g in guards),
    )


def _test_of(ledger: Sequence[LedgerRow], adapter: str) -> ScreenTestFacts | None:
    # The newest test that chose this adapter: a job is tested once, and
    # the same weights are never fitted twice, so there is at most one.
    tests = [
        r
        for r in ledger
        if isinstance(r, ScreenTestRow) and r.body.adapter_sha256 == adapter
    ]
    if not tests:
        return None
    body = tests[-1].body
    return ScreenTestFacts(
        row_id=tests[-1].row_id,
        values=ScreenValues(
            weights_sha256=body.weights_sha256,
            adapter_sha256=body.adapter_sha256,
            yes_token_id=body.yes_token_id,
            threshold_ppm=body.threshold_ppm,
        ),
        pass_mark_met=body.pass_mark_met,
    )


async def _candidate_counts(
    jobs: BenchJobs, ledger: Sequence[LedgerRow], experiments: tuple[str, str]
) -> ScreenOutcomes | Failure:
    names = [
        str(r.body.run_set["run_set"])
        for r in ledger
        if isinstance(r, RunSetRow)
        and r.experiment in experiments
        and r.body.side == "candidate"
    ]
    added = [0, 0, 0, 0]
    for name in names:
        found = await jobs.trials(name)
        if isinstance(found, Failure):
            return found
        for facts in found:
            record = None if facts.record is None else read_record(facts.record)
            # A trial with no record, or one written before the screen was
            # counted, screened nothing that can be counted.
            counts = None if record is None else record.screen
            if counts is not None:
                each = (counts.hit, counts.clear, counts.unclear, counts.unscreened)
                added = [a + b for a, b in zip(added, each, strict=True)]
    return ScreenOutcomes(*added)
