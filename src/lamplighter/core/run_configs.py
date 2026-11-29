"""The spec and parts of a turn's run, from the stored config that run takes."""

from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass

from lamplighter.core.job_runs import job_of
from lamplighter.core.run_config import RunFrom, config_for_run
from lamplighter.core.run_deps import Deps
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.run_view import view_of
from lamplighter.ports import (
    RUN_STARTED,
    Event,
    Failure,
    OccurrenceRow,
    RolloutLedger,
    rollout_state,
)

NO_CONFIG = "No config is in use. Type lamplighter config use at the Mac."


@dataclass(frozen=True)
class ConfigRunParts:
    """What the runs on one stored config are built from.

    `deps` and `spec(private)` are for an ordinary session. `private_deps`
    has the web closed, for a session that is private. A job's session
    runs on `job_spec(row, private)`, built from the job its row holds and
    private when the session is.
    """

    deps: Deps
    private_deps: Deps
    spec: Callable[[bool], RunSpec]
    job_spec: Callable[[OccurrenceRow, bool], RunSpec]


@dataclass(frozen=True)
class TurnParts:
    """The spec and the parts one turn of a session runs on."""

    spec: RunSpec
    deps: Deps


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
        self, events: Sequence[Event], job: OccurrenceRow | None, private: bool
    ) -> TurnParts | Failure:
        """Give the parts of a turn of the session whose log is `events`.

        `job` is the occurrence a job's session runs, or None, and
        `private` says the session is private.
        """
        config_id = await run_config_id(self._rollout, events, job)
        if isinstance(config_id, Failure):
            return config_id
        parts = await self._built(config_id)
        if isinstance(parts, Failure):
            return parts
        spec = parts.spec(private) if job is None else parts.job_spec(job, private)
        return TurnParts(spec, parts.private_deps if private else parts.deps)


async def run_config_id(
    rollout: RolloutLedger, events: Sequence[Event], job: OccurrenceRow | None
) -> str | Failure:
    """Give the id of the stored config the next turn of a session runs on.

    `events` is the session's log.
    A run still open keeps the config its `run_started` saved. Any other
    turn takes what `config_for_run` gives from the ledger as it is now.
    `job` is the occurrence a job's session runs, or None. `needs_user`
    with `NO_CONFIG` when the ledger names no active config, and a failure
    of the ledger as it is.
    """
    view = view_of(events)
    if isinstance(view, Failure):
        return view
    # Set only for a run still open.
    if view.portable_config_id is not None:
        return view.portable_config_id
    rows = await rollout.rows()
    if isinstance(rows, Failure):
        return rows
    chosen = config_for_run(rollout_state(rows), _run_from(events, job))
    if chosen is None:
        return Failure(
            kind="needs_user", effect="none", message=NO_CONFIG, source="config"
        )
    return chosen


def _run_from(events: Sequence[Event], job: OccurrenceRow | None) -> RunFrom:
    if job is None:
        return RunFrom("chat", None, private=False, first_config=None)
    return RunFrom(
        "job",
        job.key,
        private=job_of(job)[0].private,
        first_config=_first_config(events),
    )


def _first_config(events: Sequence[Event]) -> str | None:
    # The session's first run decides the config of every later run of it.
    for event in events:
        if event.type == RUN_STARTED:
            found = event.payload.get("portable_config_id")
            return found if isinstance(found, str) else None
    return None
