"""Puts a measurement's settings in use on the store the measurement made.

A store whose rollout ledger names no config refuses every run, so a
measurement that starts the service on a new store would end before its
first model call. The store is the measurement's own, made for it and
removed after. The settings are the repo's `lamplighter.toml` with the
measurement's folders, a policy rule that runs every command without a
question, and the tables the measurement adds, such as `[code]` or a
route moved to the local model. Your yes to run the measurement stands for
the yes `lamplighter config use` asks for them, and the row says so.
"""

import asyncio
import dataclasses
import io

from lamplighter.app.config import read_place
from lamplighter.app.config_commands import use_draft
from lamplighter.app.config_record import read_draft
from lamplighter.app.main import config_parts, rollout_ledger
from lamplighter.ports import Failure, config_record_id, rollout_state
from scripts.measure.own_settings import Own

REASON = "A measurement's own store, on your yes to run the measurement."


def _your_measurement_yes(question: str) -> str:
    """Answer `config use`'s question with the yes you gave the measurement."""
    del question
    return "yes"


def _active(own: Own) -> str | None:
    rows = asyncio.run(rollout_ledger(str(own.store)).rows())
    if isinstance(rows, Failure):
        raise SystemExit(f"The measurement's ledger could not be read: {rows.message}")
    return rollout_state(rows).active


def _draft_id(own: Own) -> str:
    draft = read_draft(own.settings)
    if isinstance(draft, str):
        raise SystemExit(f"The measurement's settings do not load: {draft}")
    return config_record_id(draft.record)


def put_in_use(own: Own) -> None:
    """Put `own`'s settings in use on a store with none; stop if that is refused.

    A store with another config in use stops the measurement instead: only
    a store with none has nothing a yes typed here could end.
    """
    active = _active(own)
    if active == _draft_id(own):
        return
    if active is not None:
        raise SystemExit(
            f"The measurement's store has config {active} in use, not its settings."
        )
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
