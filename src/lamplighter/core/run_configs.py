"""The spec and parts of a turn's run, from the stored config that run takes."""

import dataclasses
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass

from lamplighter.core.coding_start import CopyParts
from lamplighter.core.job_runs import job_of
from lamplighter.core.observers import Observers
from lamplighter.core.occurrence_facts import is_rehearsal_key
from lamplighter.core.run_config import RunFrom, RunOrigin, config_for_run
from lamplighter.core.run_deps import Deps
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.run_view import view_of
from lamplighter.core.session_model import starts_on_this_mac
from lamplighter.core.session_privacy import open_run_is_kept
from lamplighter.ports import (
    RUN_STARTED,
    Event,
    Failure,
    OccurrenceRow,
    RolloutLedger,
    rollout_state,
)

NO_CONFIG = (
    "No settings are in use yet. Finish setting Lamplighter up in the app, or type"
    " lamplighter config use at the Mac."
)


@dataclass(frozen=True)
class ConfigRunParts:
    """What the runs on one stored config are built from.

    `deps` and `spec(kept_here)` are for an ordinary session, and for a run
    your message starts in a job's. `kept_deps` lacks the tool that
    proposes a skill, for a session that is kept here. A job's runs are on
    `job_spec(row, kept_here)`, built from the job its row holds and kept here
    when the session is. A shadow session rehearses the job of its row on
    `shadow_spec(row, kept_here)`, kept here when the job is.
    A call the app hands over runs on `handed_spec(kept_here)`.
    `copies` give the ports of a run in a coding session's copy, or are
    None when no copy can be made.
    """

    deps: Deps
    kept_deps: Deps
    spec: Callable[[bool], RunSpec]
    job_spec: Callable[[OccurrenceRow, bool], RunSpec]
    shadow_spec: Callable[[OccurrenceRow, bool], RunSpec]
    handed_spec: Callable[[bool], RunSpec]
    copies: CopyParts | None


@dataclass(frozen=True)
class TurnParts:
    """The spec and the parts one turn of a session runs on.

    `copies` are those of its config in a coding session's copy, or None
    when the turn's config gives none.
    """

    spec: RunSpec
    deps: Deps
    copies: CopyParts | None


async def kept_if_it_starts_here(
    parts_when: Callable[[bool], Awaitable[TurnParts | Failure]],
    kept_here: bool,
    is_open: bool,
) -> TurnParts | Failure:
    """Give a turn's parts, kept here when its new run is set to start on this Mac.

    This is the one place that says so for every way a run starts: your
    message, a job, a run done again. `parts_when(kept_here)` gives the parts
    either way, and `kept_here` says that something the run works on is kept
    already. An open run, `is_open`, stays what it began as, so choosing
    another main model while it waits for you changes nothing in it.
    """
    turn = await parts_when(kept_here)
    if isinstance(turn, Failure) or kept_here or is_open:
        return turn
    return await parts_when(True) if starts_on_this_mac(turn.spec) else turn


class RunConfigs:
    """Chooses the stored config of each turn's run, and gives the parts of it.

    Callers can rely on this:

    - A run already open carries on on the config its `run_started`
      saved, so a promotion or a restart moves no run in the middle. One
      saved before configs were stored takes a config as a new run does.
    - Any other turn takes the config `config_for_run` gives, from the
      rollout ledger as it is read for that turn, so a promotion or a
      revert is seen by the next run that starts.
    - `needs_user` with `NO_CONFIG` when the ledger names no active config,
      and a failure of the ledger or of `built` as it is.
    - A rehearsal beside a job that has not started gets None once its
      rollout has left the shadow stage, so it never starts. A rehearsal
      you asked for takes the active config.
    - A rehearsal of a job kept on this Mac, or one that starts on a model
      here, is kept here too: it runs on the kept deps.
    """

    def __init__(
        self,
        rollout: RolloutLedger,
        built: Callable[[str], Awaitable[ConfigRunParts | Failure]],
    ) -> None:
        """Read the rollout from `rollout`; get each config's parts from `built`."""
        self._rollout = rollout
        self._built = built

    async def __call__(
        self, events: Sequence[Event], job: OccurrenceRow | None, kept_here: bool
    ) -> TurnParts | Failure:
        """Give the parts of a turn of the session whose log is `events`.

        `job` is the occurrence whose job's run it is, or None, and
        `kept_here` says the session is kept here.
        """
        config_id = await run_config_id(self._rollout, events, job)
        if isinstance(config_id, Failure):
            return config_id
        parts = await self._built(config_id)
        if isinstance(parts, Failure):
            return parts
        spec = parts.spec(kept_here) if job is None else parts.job_spec(job, kept_here)
        deps = parts.kept_deps if kept_here else parts.deps
        return TurnParts(spec, deps, parts.copies)

    async def handed(
        self, events: Sequence[Event], kept_here: bool
    ) -> TurnParts | Failure:
        """Give the parts of a turn of a session that makes one handed call.

        `events` is the session's log. It takes its config as a chat does.
        """
        config_id = await run_config_id(self._rollout, events, None)
        if isinstance(config_id, Failure):
            return config_id
        parts = await self._built(config_id)
        if isinstance(parts, Failure):
            return parts
        deps = parts.kept_deps if kept_here else parts.deps
        return TurnParts(parts.handed_spec(kept_here), deps, None)

    async def rehearsal(
        self, events: Sequence[Event], row: OccurrenceRow
    ) -> TurnParts | None | Failure:
        """Give the parts of a turn of a shadow session, which rehearses `row`.

        `events` is the session's log. None when a rehearsal beside a job
        is not to start: no candidate is in shadow.
        """
        origin: RunOrigin = "rehearsal" if is_rehearsal_key(row.key) else "shadow"
        open_one = open_run_is_kept(events)
        kept = job_of(row).kept_here if open_one is None else open_one
        run = RunFrom(origin, row.key, first_config=None)
        config_id = await _config_id(self._rollout, events, run)
        if config_id is None or isinstance(config_id, Failure):
            return config_id
        parts = await self._built(config_id)
        if isinstance(parts, Failure):
            return parts

        async def parts_when(kept_here: bool) -> TurnParts:
            # Nobody watches a rehearsal, so no line of it is shown anywhere.
            chosen = parts.kept_deps if kept_here else parts.deps
            deps = dataclasses.replace(chosen, observers=Observers())
            spec = parts.shadow_spec(row, kept_here)
            if origin == "rehearsal":
                spec = dataclasses.replace(spec, reads_off_mac=True)
            # A rehearsal is never carried on in a copy.
            return TurnParts(spec, deps, None)

        return await kept_if_it_starts_here(
            parts_when, kept, is_open=open_one is not None
        )


def is_no_config(failure: Failure) -> bool:
    """Say whether `failure` is the one given when no config is in use."""
    return failure.kind == "needs_user" and failure.message == NO_CONFIG


async def run_config_id(
    rollout: RolloutLedger, events: Sequence[Event], job: OccurrenceRow | None
) -> str | Failure:
    """Give the id of the stored config the next turn of a session runs on.

    `events` is the session's log.
    A run still open keeps the config its `run_started` saved. Any other
    turn takes what `config_for_run` gives from the ledger as it is now.
    `job` is the occurrence whose job's run it is, or None. `needs_user`
    with `NO_CONFIG` when the ledger names no active config, and a failure
    of the ledger as it is.
    """
    chosen = await _config_id(rollout, events, _run_from(events, job))
    if chosen is None:
        return Failure(
            kind="needs_user", effect="none", message=NO_CONFIG, source="config"
        )
    return chosen


async def _config_id(
    rollout: RolloutLedger, events: Sequence[Event], run: RunFrom
) -> str | None | Failure:
    # The config of a run still open, or else the rollout's choice now.
    view = view_of(events)
    if isinstance(view, Failure):
        return view
    # Set only for a run still open.
    if view.portable_config_id is not None:
        return view.portable_config_id
    rows = await rollout.rows()
    if isinstance(rows, Failure):
        return rows
    return config_for_run(rollout_state(rows), run)


def _run_from(events: Sequence[Event], job: OccurrenceRow | None) -> RunFrom:
    if job is None:
        return RunFrom("chat", None, first_config=None)
    return RunFrom(
        "job",
        job.key,
        first_config=_first_config(events),
    )


def _first_config(events: Sequence[Event]) -> str | None:
    # The session's first run decides the config of every later run of it.
    for event in events:
        if event.type == RUN_STARTED:
            found = event.payload.get("portable_config_id")
            return found if isinstance(found, str) else None
    return None
