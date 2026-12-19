"""The wire of the capability `reruns`: what asking a model again needs."""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime

from lamplighter.app.link.own_parts import WireSources
from lamplighter.app.model_set import ModelSet
from lamplighter.app.model_settings import ModelEntry
from lamplighter.core import DailyCaps
from lamplighter.ports import ActStore, Clock


@dataclass(frozen=True)
class Asker:
    """What asking again needs, which only the running service has.

    `entries` are the models of the settings the service runs on, whose
    prices give a call's cost, and `models` builds their clients, which
    the caller closes.
    `keep_here` says whether you keep all work on this Mac now. `caps` are
    the day's caps, and `acts` saves what a paid call spent in the service's
    own session, so the caps count it. `models_down` gives each model on
    this Mac that has not answered for three ticks.
    """

    entries: Sequence[ModelEntry]
    models: Callable[[], ModelSet]
    keep_here: Callable[[], bool]
    caps: DailyCaps
    acts: ActStore
    models_down: Callable[[], Mapping[str, datetime]]
    clock: Clock


@dataclass(frozen=True)
class RerunParts:
    """The asker, which the reader has none of: it calls no model."""

    asker: Asker | None = None


def wire_reruns(sources: WireSources) -> RerunParts:
    """Build the parts of `reruns`: the service's asker, or none in the reader."""
    running = sources.service
    if running is None:
        return RerunParts()
    asker = Asker(
        entries=sources.config.models,
        models=lambda: running.parts.models(sources.config),
        keep_here=lambda: running.settings.get().keep_here,
        caps=running.caps,
        acts=running.opened.acts,
        models_down=running.models_down,
        clock=sources.clock,
    )
    return RerunParts(asker)
