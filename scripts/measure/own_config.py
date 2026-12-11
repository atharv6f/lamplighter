"""Puts a measurement's settings in use on the store the measurement made.

A store whose rollout ledger names no config refuses every run, so a
measurement that starts the service on a new store would end before its
first model call. The store is the measurement's own, made for it and
removed after, and the settings are the repo's `lamplighter.toml` with
the measurement's folders, so your yes to run the measurement stands for
the yes `lamplighter config use` asks: the row says so.
"""

import asyncio
import dataclasses
import io

from lamplighter.app.config import read_place
from lamplighter.app.config_commands import use_draft
from lamplighter.app.main import config_parts
from scripts.measure.own_settings import Own

REASON = "A measurement's own store, on your yes to run the measurement."


def _your_measurement_yes(question: str) -> str:
    """Answer `config use`'s question with the yes you gave the measurement."""
    del question
    return "yes"


def put_in_use(own: Own) -> None:
    """Put `own`'s settings in use on its store, unless they are; stop if refused."""
    out, errors = io.StringIO(), io.StringIO()
    parts = dataclasses.replace(
        config_parts(own.settings, read_place(own.settings)),
        ask=_your_measurement_yes,
        out=out,
        errors=errors,
    )
    if asyncio.run(use_draft(parts, REASON)) != 0:
        said = (errors.getvalue() + out.getvalue()).strip()
        raise SystemExit(f"The measurement's settings could not be put in use: {said}")
