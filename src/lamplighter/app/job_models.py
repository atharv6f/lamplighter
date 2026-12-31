"""The models a job can be given, by the names the app shows for them."""

from collections.abc import Container
from pathlib import Path

from lamplighter.app.config import Config
from lamplighter.app.config_record import draft_now
from lamplighter.core.model_called import NamedModel


async def models_for_jobs(
    config: Config, settings: Path | None, callable_now: Container[str]
) -> tuple[NamedModel, ...]:
    """Give each model of `config` that a job's runs can use.

    A run calls tools, so one that calls none is left out. So is one that is not in
    `callable_now`, such as a paid one with no key: a run would pass it over, and
    another would answer than the one you were told. A stored config has no
    names for people: those are only in the settings file, and a model with none
    there goes by the name its provider gives it.
    """
    draft = "" if settings is None else await draft_now(settings)
    names = {} if isinstance(draft, str) else {**draft.labels, **draft.shown_as}
    return tuple(
        NamedModel(entry.name, names.get(entry.name, entry.profile.model))
        for entry in config.models
        if entry.profile.tool_calls and entry.name in callable_now
    )
