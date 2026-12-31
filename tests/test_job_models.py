"""The models a job can be given, as the settings file names them."""

import asyncio
import dataclasses
from pathlib import Path

from lamplighter.app.config import load_config
from lamplighter.app.job_models import models_for_jobs
from lamplighter.core.model_called import NamedModel
from tests.settings_text import labelled, with_local

EVERY = ("local", "frontier")


def test_a_model_that_no_run_could_call_now_is_none_for_a_job(tmp_path: Path) -> None:
    # A paid one with no key, which a run passes over.
    settings = tmp_path / "lamplighter.toml"
    settings.write_text(with_local())
    found = asyncio.run(models_for_jobs(load_config(settings), None, ("local",)))
    assert [each.name for each in found] == ["local"]


def test_each_model_goes_by_the_name_the_app_shows(tmp_path: Path) -> None:
    settings = tmp_path / "lamplighter.toml"
    settings.write_text(labelled(with_local(), "local", "Qwen4 35B"))
    config = load_config(settings)
    paid = next(each for each in config.models if each.name == "frontier")
    # A stored config, as the one in use is, has no name for people.
    models = tuple(dataclasses.replace(each, label=None) for each in config.models)
    stored = dataclasses.replace(config, models=models)
    assert set(asyncio.run(models_for_jobs(stored, settings, EVERY))) == {
        NamedModel("local", "Qwen4 35B"),
        NamedModel("frontier", paid.profile.model),
    }


def test_a_model_that_calls_no_tools_is_none_for_a_job(tmp_path: Path) -> None:
    settings = tmp_path / "lamplighter.toml"
    settings.write_text(with_local())
    config = load_config(settings)
    models = tuple(
        dataclasses.replace(
            each,
            profile=dataclasses.replace(
                each.profile, tool_calls=each.name == "frontier"
            ),
        )
        for each in config.models
    )
    found = asyncio.run(
        models_for_jobs(dataclasses.replace(config, models=models), None, EVERY)
    )
    assert [each.name for each in found] == ["frontier"]
