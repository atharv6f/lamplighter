"""The config of each turn's run: kept by an open run, else chosen from the rollout."""

import asyncio
import dataclasses
from collections.abc import Sequence

from lamplighter.adapters.in_memory import InMemoryRolloutLedger
from lamplighter.core import (
    NO_CONFIG,
    ConfigRunParts,
    CopyDeps,
    CopyParts,
    RunConfigs,
    TurnParts,
)
from lamplighter.core.observers import ModelCallStarted, Observers
from lamplighter.core.occurrence_facts import REHEARSAL_KEY_END
from lamplighter.core.run_deps import Deps
from lamplighter.core.run_spec import RunSpec
from lamplighter.ports import (
    RUN_STARTED,
    Event,
    Failure,
    JsonObject,
    OccurrenceRow,
    RolloutRow,
    WorkspaceHandle,
)
from tests.loop_kit import in_memory
from tests.model_by_request import ModelByRequest
from tests.rollout_kit import FIRST, SECOND, in_share, override
from tests.run_history import SPEC, History
from tests.test_job_runs import row_of
from tests.test_run_config import DRAWN_IN
from tests.test_service_caps import answer_at_once

GONE = Failure(kind="unavailable", effect="none", message="Gone.", source="m")
DEPS = in_memory(ModelByRequest(answer_at_once)).deps
KEPT_DEPS = dataclasses.replace(DEPS, models={})


class Built:
    """Each config's parts, told apart by the config id their specs carry."""

    def __init__(self, failure: Failure | None = None, deps: Deps = DEPS) -> None:
        self.asked: list[str] = []
        self._failure = failure
        self._deps = deps
        # Each config's own ports in a copy, made once.
        self.copies: dict[str, CopyParts] = {}

    async def __call__(self, config_id: str) -> ConfigRunParts | Failure:
        self.asked.append(config_id)
        if self._failure is not None:
            return self._failure

        def spec(kept_here: bool) -> RunSpec:
            return dataclasses.replace(
                SPEC, portable_config_id=config_id, kept_here=kept_here
            )

        def job_spec(row: OccurrenceRow, kept_here: bool) -> RunSpec:
            return dataclasses.replace(
                spec(kept_here), portable_config_id=f"{config_id} for {row.key}"
            )

        def shadow_spec(row: OccurrenceRow, kept_here: bool) -> RunSpec:
            return dataclasses.replace(
                spec(kept_here), portable_config_id=f"{config_id} rehearsing {row.key}"
            )

        def handed_spec(kept_here: bool) -> RunSpec:
            return dataclasses.replace(
                spec(kept_here), portable_config_id=f"{config_id} for a handed call"
            )

        copies = self.copies.setdefault(config_id, CopyParts(no_copy, no_copy))
        return ConfigRunParts(
            self._deps, KEPT_DEPS, spec, job_spec, shadow_spec, handed_spec, copies
        )


def no_copy(handle: WorkspaceHandle) -> CopyDeps:
    raise AssertionError(f"no turn here runs in {handle.folder}")


class Unreadable(InMemoryRolloutLedger):
    """A ledger whose rows cannot be read."""

    async def rows(self) -> Sequence[RolloutRow] | Failure:
        return GONE


def ledger(*rows: RolloutRow) -> InMemoryRolloutLedger:
    made = InMemoryRolloutLedger()
    for row in rows:
        assert asyncio.run(made.append(row)) is None
    return made


def turn(
    rollout: InMemoryRolloutLedger,
    events: Sequence[Event] = (),
    job: OccurrenceRow | None = None,
    kept_here: bool = False,
    built: Built | None = None,
) -> TurnParts | Failure:
    chooser = RunConfigs(rollout, built or Built())
    return asyncio.run(chooser(events, job, kept_here))


def config_of(found: TurnParts | Failure) -> str:
    assert isinstance(found, TurnParts), found
    return found.spec.portable_config_id


def open_on(config_id: str) -> tuple[Event, ...]:
    return tuple(History().start(portable_config_id=config_id).events)


def ended_on(config_id: str) -> tuple[Event, ...]:
    history = History().start(portable_config_id=config_id)
    history.end("done", "")
    return tuple(history.events)


PROMOTED = ledger(override(FIRST, None), override(SECOND, FIRST))


def test_a_new_run_takes_the_active_config_as_the_ledger_is_now() -> None:
    assert config_of(turn(ledger(override(FIRST, None)))) == FIRST
    assert config_of(turn(PROMOTED)) == SECOND
    assert config_of(turn(PROMOTED, ended_on(FIRST))) == SECOND


def test_an_open_run_keeps_the_config_it_started_on() -> None:
    built = Built()
    assert config_of(turn(PROMOTED, open_on(FIRST), built=built)) == FIRST
    assert built.asked == [FIRST]


def test_an_open_run_saved_with_no_stored_config_takes_the_active_one() -> None:
    # A run saved before stored configs: its start names no portable id.
    events = [
        dataclasses.replace(event, payload=_no_stored_config(event.payload))
        if event.type == RUN_STARTED
        else event
        for event in open_on(FIRST)
    ]
    assert config_of(turn(PROMOTED, events)) == SECOND


def _no_stored_config(payload: JsonObject) -> JsonObject:
    kept = {key: value for key, value in payload.items() if key != "portable_config_id"}
    return {**kept, "config_id": "c" * 64}


def test_a_jobs_later_run_keeps_its_first_runs_config() -> None:
    job = row_of()
    assert config_of(turn(PROMOTED, ended_on(FIRST), job)) == f"{FIRST} for {job.key}"
    # The first run decides, whatever a later one ran on.
    history = History().start(portable_config_id=FIRST)
    history.end("done", "")
    history.start(run_id="run-2", portable_config_id=SECOND)
    history.end("done", "")
    found = turn(PROMOTED, tuple(history.events), job)
    assert config_of(found) == f"{FIRST} for {job.key}"


def test_a_jobs_first_run_is_drawn_into_the_share_by_its_occurrence() -> None:
    drawn = dataclasses.replace(row_of(), key=DRAWN_IN)
    rollout = ledger(*in_share())
    assert config_of(turn(rollout, (), drawn)) == f"{SECOND} for {DRAWN_IN}"
    # One kept on this Mac is drawn too: it runs on the candidate's model here.
    kept = dataclasses.replace(row_of("kept_here = true"), key=DRAWN_IN)
    assert config_of(turn(rollout, (), kept)) == f"{SECOND} for {DRAWN_IN}"


def test_a_session_kept_here_takes_the_parts_for_it() -> None:
    found = turn(ledger(override(FIRST, None)), kept_here=True)
    assert isinstance(found, TurnParts)
    assert (found.deps, found.spec.kept_here) == (KEPT_DEPS, True)
    found = turn(ledger(override(FIRST, None)))
    assert isinstance(found, TurnParts)
    assert (found.deps, found.spec.kept_here) == (DEPS, False)


def test_a_turn_gets_the_ports_in_a_copy_of_its_own_config() -> None:
    built = Built()
    found = turn(ledger(override(FIRST, None), override(SECOND, FIRST)), built=built)
    assert isinstance(found, TurnParts)
    assert found.copies is built.copies[SECOND]
    assert set(built.copies) == {SECOND}


def test_with_no_active_config_no_run_starts() -> None:
    found = turn(InMemoryRolloutLedger())
    assert isinstance(found, Failure)
    assert (found.kind, found.message) == ("needs_user", NO_CONFIG)


def test_a_failure_of_the_ledger_or_of_the_parts_is_given_as_it_is() -> None:
    assert turn(Unreadable()) == GONE
    assert turn(ledger(override(FIRST, None)), built=Built(GONE)) == GONE


def in_shadow(config: str = SECOND, active: str = FIRST) -> list[RolloutRow]:
    """Give the rows from the first override to a candidate in shadow."""
    return in_share(config, active)[:4]


async def shown(started: ModelCallStarted) -> None:
    del started


# Parts whose runs a chat attached to the session would be shown.
WATCHED = dataclasses.replace(DEPS, observers=Observers(before_model=(shown,)))


def rehearsal(
    rollout: InMemoryRolloutLedger,
    events: Sequence[Event] = (),
    row: OccurrenceRow | None = None,
) -> TurnParts | None | Failure:
    chooser = RunConfigs(rollout, Built(deps=WATCHED))
    return asyncio.run(chooser.rehearsal(events, row or row_of()))


def yours(*fields: str) -> OccurrenceRow:
    """Give the row of a rehearsal you asked for, of the made-up job."""
    row = row_of(*fields)
    return dataclasses.replace(row, key=row.key + REHEARSAL_KEY_END)


def test_a_rehearsal_takes_the_candidate_in_shadow_with_nobody_watching() -> None:
    found = rehearsal(ledger(*in_shadow()))
    assert isinstance(found, TurnParts), found
    assert found.spec.portable_config_id == f"{SECOND} rehearsing {row_of().key}"
    assert found.deps == dataclasses.replace(WATCHED, observers=Observers())
    # A rehearsal is never carried on in a copy.
    assert found.copies is None
    # The real run beside it makes the job's reads.
    assert not found.spec.reads_off_mac


def test_a_rehearsal_that_has_not_started_once_the_shadow_is_over_never_starts() -> (
    None
):
    assert rehearsal(ledger(*in_share())) is None
    assert rehearsal(ledger(override(FIRST, None))) is None


def test_a_rehearsal_already_open_carries_on_on_its_config() -> None:
    found = rehearsal(ledger(*in_share()), open_on(SECOND))
    assert isinstance(found, TurnParts), found
    assert found.spec.portable_config_id == f"{SECOND} rehearsing {row_of().key}"


def test_a_failure_of_the_ledger_ends_a_rehearsal_s_turn() -> None:
    chooser = RunConfigs(Unreadable(), Built())
    assert asyncio.run(chooser.rehearsal((), row_of())) == GONE


def test_a_rehearsal_you_asked_for_takes_the_active_config() -> None:
    # The candidate in shadow is left to the rehearsals beside the jobs.
    found = rehearsal(ledger(*in_shadow()), row=yours())
    assert isinstance(found, TurnParts), found
    assert found.spec.portable_config_id == f"{FIRST} rehearsing {yours().key}"
    assert found.deps == dataclasses.replace(WATCHED, observers=Observers())
    assert not found.spec.kept_here
    assert found.spec.reads_off_mac


def test_a_rehearsal_you_asked_for_needs_no_candidate() -> None:
    found = rehearsal(ledger(override(FIRST, None)), row=yours())
    assert isinstance(found, TurnParts), found
    assert found.spec.portable_config_id == f"{FIRST} rehearsing {yours().key}"


def test_a_rehearsal_of_a_kept_job_is_kept() -> None:
    found = rehearsal(
        ledger(override(FIRST, None)), row=yours("kept_here = true", 'channel = "mac"')
    )
    assert isinstance(found, TurnParts), found
    assert found.spec.kept_here
    assert found.deps == dataclasses.replace(KEPT_DEPS, observers=Observers())
