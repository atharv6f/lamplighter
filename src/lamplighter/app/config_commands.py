"""The `config` commands: what is in use, and your draft put into use on your yes."""

import argparse
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import TextIO

from lamplighter.app.active_config import NO_CONFIG
from lamplighter.app.config import load_config
from lamplighter.app.config_files import changed_files, config_files, files_diff
from lamplighter.app.config_record import config_record, refused_config
from lamplighter.core import typed_answer
from lamplighter.ports import (
    Approval,
    Clock,
    ConfigStore,
    Failure,
    IdSource,
    JsonObject,
    MoveRow,
    OverrideBody,
    OverrideRow,
    PromotedMove,
    RevertedMove,
    RolloutLedger,
    RolloutRow,
    RolloutState,
    config_record_id,
    rollout_state,
    utc_text,
)

NEEDS_TERMINAL = "config use asks for your yes, so it needs a terminal."
QUESTION = "Use your draft? Type yes: "
DRAFT_REASON = "Your draft."
# A put still going on is never this old, so what is left is a cut write.
_CUT_WRITE_AGE = timedelta(days=1)
# The fewest characters of an id that may name a config, as the rows'
# messages show it.
_LEAST_PREFIX = 8


@dataclass(frozen=True, slots=True)
class ConfigParts:
    """What the `config` commands use.

    `settings` is the settings file, whose behaviour tables and your own
    folder are your draft. `revision` is the code's revision, saved on
    each row. `ask` prints a question and gives the line typed, or None
    when the input ends. It is None when there is no terminal.
    """

    settings: Path
    configs: ConfigStore
    rollout: RolloutLedger
    clock: Clock
    ids: IdSource
    revision: str
    ask: Callable[[str], str | None] | None
    out: TextIO
    errors: TextIO


def add_config_parts(config: argparse.ArgumentParser) -> None:
    """Add the four parts of `config` to its parser."""
    parts = config.add_subparsers(dest="action", required=True)
    parts.add_parser("status", help="show the config in use and how your draft differs")
    use = parts.add_parser("use", help="put your draft into use, on your yes")
    use.add_argument("--reason", default=DRAFT_REASON)
    show = parts.add_parser("show", help="print a stored config, the one in use first")
    show.add_argument("id", nargs="?")
    diff = parts.add_parser("diff", help="print how two stored configs differ")
    diff.add_argument("old")
    diff.add_argument("new")


async def config_command(args: argparse.Namespace, parts: ConfigParts) -> int:
    """Run the part of `config` the command line names, and give its exit code.

    0 when the command did its job, 1 when it refused or a store failed.
    """
    match args.action:
        case "status":
            return await config_status(parts)
        case "use":
            return await use_draft(parts, args.reason)
        case "show":
            return await show_config(parts, args.id)
        case _:
            return await diff_configs(parts, args.old, args.new)


async def config_status(parts: ConfigParts) -> int:
    """Print the active config and its row, your draft, how they differ and the rollout.

    It also removes what cut writes left in the store more than a day ago.
    """
    rows = await parts.rollout.rows()
    if isinstance(rows, Failure):
        return _failed(parts, rows)
    state = rollout_state(rows)
    active = await _active_record(parts, state)
    if isinstance(active, Failure):
        return _failed(parts, active)
    _print_active(parts, rows, state)
    _print_draft(parts, active)
    rollout = state.rollout
    if rollout is None:
        parts.out.write("No candidate is in rollout.\n")
    else:
        parts.out.write(f"In rollout: {rollout.candidate}, at {rollout.stage}.\n")
    removed = await parts.configs.remove_cut_writes(parts.clock.now() - _CUT_WRITE_AGE)
    if isinstance(removed, Failure):
        return _failed(parts, removed)
    if removed:
        parts.out.write(f"Removed {removed} files that cut writes left.\n")
    return 0


async def use_draft(parts: ConfigParts, reason: str) -> int:
    """Show how your draft differs from the active config, and make it active on a yes.

    The draft is stored, then one `override` row names it, approved by
    you. A kill between the two leaves a stored config that no row names,
    which changes nothing. When another row made a config active since the
    rows were read, the ledger refuses the override.
    """
    if parts.ask is None:
        parts.errors.write(NEEDS_TERMINAL + "\n")
        return 1
    draft = _draft(parts)
    if isinstance(draft, str):
        parts.errors.write(f"Your draft does not load: {draft}\n")
        return 1
    refused = refused_config(draft)
    if refused is not None:
        return _failed(parts, refused)
    rows = await parts.rollout.rows()
    if isinstance(rows, Failure):
        return _failed(parts, rows)
    state = rollout_state(rows)
    draft_id = config_record_id(draft)
    if draft_id == state.active:
        parts.out.write("Your draft is the config in use.\n")
        return 0
    active = await _active_record(parts, state)
    if isinstance(active, Failure):
        return _failed(parts, active)
    before = {} if active is None else config_files(active)
    parts.out.write(
        files_diff(_short(state.active), before, "draft", config_files(draft))
    )
    rollout = state.rollout
    if rollout is not None:
        # An override ends a rollout, so the yes is asked knowing it.
        parts.out.write(
            f"This ends the rollout of {rollout.candidate}, at {rollout.stage},"
            " and puts it out of use.\n"
        )
    typed = parts.ask(QUESTION)
    if typed is None or typed_answer(typed) != "yes":
        parts.out.write("Nothing was changed.\n")
        return 1
    return await _put_in_use(parts, draft, state.active, reason)


async def show_config(parts: ConfigParts, named: str | None) -> int:
    """Print a stored config as its files, the active one when none is named."""
    config_id = await _named_or_active(parts, named)
    if isinstance(config_id, Failure):
        return _failed(parts, config_id)
    record = await parts.configs.get(config_id)
    if isinstance(record, Failure):
        return _failed(parts, record)
    parts.out.write(f"Config {config_id}\n")
    for name, text in config_files(record).items():
        parts.out.write(f"\n== {name} ==\n{text}")
        if not text.endswith("\n"):
            parts.out.write("\n")
    return 0


async def diff_configs(parts: ConfigParts, old: str, new: str) -> int:
    """Print the unified diff of two stored configs, file by file."""
    records: list[JsonObject] = []
    for named in (old, new):
        config_id = await _stored_id(parts, named)
        if isinstance(config_id, Failure):
            return _failed(parts, config_id)
        record = await parts.configs.get(config_id)
        if isinstance(record, Failure):
            return _failed(parts, record)
        records.append(record)
    diff = files_diff(
        old[:_LEAST_PREFIX],
        config_files(records[0]),
        new[:_LEAST_PREFIX],
        config_files(records[1]),
    )
    parts.out.write(diff or "The two configs are the same.\n")
    return 0


async def _put_in_use(
    parts: ConfigParts, draft: JsonObject, previous: str | None, reason: str
) -> int:
    config_id = await parts.configs.put(draft)
    if isinstance(config_id, Failure):
        return _failed(parts, config_id)
    row = OverrideRow(
        kind="override",
        row_id=parts.ids.new_id(),
        at=utc_text(parts.clock.now()),
        by="you",
        code_revision=parts.revision,
        body=OverrideBody(
            config=config_id,
            previous=previous,
            candidate=None,
            reason=reason,
            unmeasured=False,
            approved_by=Approval(kind="you", rule=None),
        ),
    )
    refused = await parts.rollout.append(row)
    if refused is not None:
        return _failed(parts, refused)
    parts.out.write(f"Config {config_id} is in use.\n")
    return 0


def _draft(parts: ConfigParts) -> JsonObject | str:
    # The record of the settings file and your own folder, or why they do
    # not load. What reading left out is said, since it is not in the draft.
    try:
        config = load_config(parts.settings)
    except ValueError as error:
        return str(error)
    for line in config.own.refused:
        parts.errors.write(line + "\n")
    return config_record(config)


async def _active_record(
    parts: ConfigParts, state: RolloutState
) -> JsonObject | Failure | None:
    if state.active is None:
        return None
    return await parts.configs.get(state.active)


def _print_active(
    parts: ConfigParts, rows: Sequence[RolloutRow], state: RolloutState
) -> None:
    made_active = _last_made_active(rows)
    if state.active is None or made_active is None:
        parts.out.write(NO_CONFIG + "\n")
        return
    parts.out.write(
        f"In use: {state.active}, since {made_active.at}, by the"
        f" {_move_name(made_active)} row {made_active.row_id}.\n"
    )


def _last_made_active(rows: Sequence[RolloutRow]) -> RolloutRow | None:
    # Every override, promotion and revert the ledger let in made its
    # config active, so the last of them made the active one.
    return next((row for row in reversed(rows) if _move_name(row)), None)


def _move_name(row: RolloutRow) -> str:
    if isinstance(row, OverrideRow):
        return "override"
    if isinstance(row, MoveRow) and isinstance(row.body, PromotedMove | RevertedMove):
        return row.body.stage
    return ""


def _print_draft(parts: ConfigParts, active: JsonObject | None) -> None:
    draft = _draft(parts)
    if isinstance(draft, str):
        parts.out.write(f"Your draft does not load: {draft}\n")
        return
    refused = refused_config(draft)
    if refused is not None:
        parts.out.write(f"Your draft cannot be used: {refused.message}\n")
        return
    parts.out.write(f"Your draft: {config_record_id(draft)}.\n")
    if active is not None:
        _print_changed(parts, active, draft)


def _print_changed(parts: ConfigParts, active: JsonObject, draft: JsonObject) -> None:
    changed = changed_files(config_files(active), config_files(draft))
    if not changed:
        parts.out.write("Your draft is the config in use.\n")
        return
    parts.out.write("Your draft differs from it in:\n")
    for name in changed:
        parts.out.write(f"  {name}\n")


async def _named_or_active(parts: ConfigParts, named: str | None) -> str | Failure:
    if named is not None:
        return await _stored_id(parts, named)
    rows = await parts.rollout.rows()
    if isinstance(rows, Failure):
        return rows
    active = rollout_state(rows).active
    if active is None:
        return Failure(
            kind="needs_user", effect="none", message=NO_CONFIG, source="config"
        )
    return active


async def _stored_id(parts: ConfigParts, named: str) -> str | Failure:
    # A whole id, or a start of one that names one stored config.
    ids = await parts.configs.ids()
    if isinstance(ids, Failure):
        return ids
    found = [
        config_id
        for config_id in ids
        if len(named) >= _LEAST_PREFIX and config_id.startswith(named)
    ]
    if len(found) == 1:
        return found[0]
    reason = "names more than one" if found else "names no"
    return Failure(
        kind="invalid_input",
        effect="none",
        message=f"{named[:64]!r} {reason} stored config. Give at least"
        f" {_LEAST_PREFIX} characters of its id.",
        source="config",
    )


def _short(config_id: str | None) -> str:
    return "none" if config_id is None else config_id[:_LEAST_PREFIX]


def _failed(parts: ConfigParts, failure: Failure) -> int:
    parts.errors.write(failure.message + "\n")
    return 1
