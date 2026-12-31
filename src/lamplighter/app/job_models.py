"""The models a job can be given, by the names the app shows for them."""

from pathlib import Path

from lamplighter.app.config import Config
from lamplighter.app.config_record import draft_now
from lamplighter.core.model_called import NamedModel


async def models_for_jobs(
    config: Config, settings: Path | None
) -> tuple[NamedModel, ...]:
    """Give each model of `config` that a job's runs can use.

    A run calls tools, so one that calls none is left out. A stored config has no
    names for people: those are only in the settings file, and a model with none
    there goes by the name its provider gives it.
    """
    draft = "" if settings is None else await draft_now(settings)
    names = {} if isinstance(draft, str) else {**draft.labels, **draft.shown_as}
    return tuple(
        NamedModel(entry.name, names.get(entry.name, entry.profile.model))
        for entry in config.models
        if entry.profile.tool_calls
    )
