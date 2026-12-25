"""What drafting a job's check is given: models, the day's caps, a check's try."""

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from lamplighter.app.config import Config
from lamplighter.app.link.checks_parts import CheckRunning
from lamplighter.app.model_set import ModelSet
from lamplighter.core import CapsReached
from lamplighter.ports import ActChange, Failure, IdSource, ToolEntry


@dataclass(frozen=True)
class JobDrafting:
    """What only the running service gives a draft, as the reader starts no work.

    `config` gives the config in use now, whose route a run of the job
    would take, or `needs_user` with none in use and `invalid_input` with why
    it cannot run here. `models` builds that config's models for one call.
    `caps` gives the caps today has reached. `save` saves a change
    outside any act, as the note of what a drafter's call spent is.
    `tools` gives every tool a run on that config could have, all your
    accounts' too. `zone`
    gives the zone you set, which a first jobs file is written in.
    `one_at_a_time` is held by each draft while it is made, so the
    tidying of half-made drafts at its start never takes another's.
    """

    config: Callable[[], Awaitable[Config | Failure]]
    models: Callable[[Config], ModelSet]
    caps: Callable[[], Awaitable[CapsReached | Failure]]
    save: Callable[[ActChange], Awaitable[int | Failure]]
    running: CheckRunning
    tools: Callable[[Config], Awaitable[tuple[ToolEntry, ...] | Failure]]
    ids: IdSource
    code_revision: str
    zone: Callable[[], str | None]
    one_at_a_time: asyncio.Lock = field(default_factory=asyncio.Lock)
