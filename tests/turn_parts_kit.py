"""Parts that stay the same whatever config a run takes, for a test of one config."""

import asyncio
from collections.abc import Awaitable, Callable, Sequence

from lamplighter.app.chat import Tooling
from lamplighter.app.config import Config
from lamplighter.app.config_record import config_record
from lamplighter.app.main import rollout_ledger
from lamplighter.app.model_set import ModelSet
from lamplighter.core import Deps, TurnParts
from lamplighter.core.run_spec import RunSpec
from lamplighter.ports import (
    BlobStore,
    Event,
    Failure,
    config_record_id,
    rollout_state,
)
from tests.rollout_kit import override


def same_parts(
    spec: RunSpec, deps: Deps
) -> Callable[[Sequence[Event]], Awaitable[TurnParts | Failure]]:
    """Give every turn `spec` and `deps`, whatever the session's log holds."""

    async def parts(events: Sequence[Event]) -> TurnParts | Failure:
        del events
        return TurnParts(spec, deps, None)

    return parts


def same_models(models: ModelSet) -> Callable[[Config], ModelSet]:
    """Give `models` for every config."""
    return lambda config: models


def same_tooling(
    build: Callable[[BlobStore], Tooling],
) -> Callable[[Config, BlobStore], Tooling]:
    """Build the tools with `build`, whatever the config."""
    return lambda config, blobs: build(blobs)


def make_active(config: Config) -> None:
    """Make `config` the active config in the rollout ledger of its store.

    A chat's runs take the active config, as the real chat's do, which
    started on it. The record is not stored: the kits' configs name a
    scripted model adapter, which a stored config may not, and the chat
    keeps the config it started on under its id. A ledger that already
    names an active config is left as it is, so a test can start a second
    chat on the same store after another config was made active.
    """
    ledger = rollout_ledger(config.store.dir)
    own = config_record_id(config_record(config))
    rows = asyncio.run(ledger.rows())
    assert not isinstance(rows, Failure), rows
    if rollout_state(rows).active is None:
        assert asyncio.run(ledger.append(override(own, None))) is None
