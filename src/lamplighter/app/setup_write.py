"""`lamplighter setup write`: your first settings, before the service ever starts.

The app runs it once, at set-up, so it prints one line of JSON
(`app/json_line.py`). It writes three things, in this order:

1. The routes of the settings file: which models do the work that is
   not private, as `model.choose` writes them later. With no key for the
   paid model in the Keychain, the paid models' tables go too, since the
   service will not start with a paid model and no key.
2. Your draft, put in use, so the first chat has a config to run.
3. The owner file, with your zone.

A Mac where the service has ever run, or where the owner file exists,
is refused: after set-up the settings change through the service's own
acts, which may ask for your yes. The owner file goes last, so a kill
part way leaves a Mac that is still not set up, and the command run
again finds its earlier writes done and does the rest.
"""

import asyncio
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO, cast

from lamplighter.adapters import replace_flushed, without_entry
from lamplighter.app.chosen_routes import (
    chosen_ladder,
    chosen_routes,
    on_this_mac,
    routes_edit,
)
from lamplighter.app.config_record import read_draft, refused_config
from lamplighter.app.draft_in_use import VersionStores, put_in_use
from lamplighter.app.heartbeat_file import HEARTBEAT_FILE
from lamplighter.app.json_line import failed, worked
from lamplighter.app.model_settings import ModelEntry, read_model_behaviour
from lamplighter.app.owner import OWNER_FILE, Owner, write_owner, zone_of
from lamplighter.ports import (
    Failure,
    JsonObject,
    config_record_id,
    rollout_state,
)
from lamplighter.ports.owner_records import RouteChoice

ALREADY = (
    "This Mac is set up already. Change your settings from the app while"
    " the service runs."
)
FIRST_SETTINGS = "Your first settings, from set-up."
_MODELS = ("models",)
_NEEDS_THIS_MAC: frozenset[RouteChoice] = frozenset({"this_mac_only", "this_mac_first"})
_NEEDS_PAID: frozenset[RouteChoice] = frozenset({"this_mac_first", "paid_only"})


@dataclass(frozen=True, slots=True)
class SetupParts:
    """What `setup write` uses.

    `settings` is the settings file. `store_dir` is the store's folder,
    which holds the owner file and the service's heartbeat file.
    `has_key` says the paid model's key is in the Keychain. `versions`
    gives the stores of the version in use; it is called only once the
    command writes, so a refused set-up makes no store.
    """

    settings: Path
    store_dir: Path
    has_key: Callable[[], bool]
    versions: Callable[[], VersionStores]
    out: TextIO
    errors: TextIO


@dataclass(frozen=True, slots=True)
class _Refused:
    """Why set-up writes nothing: a fixed reason and the words for it."""

    reason: str
    message: str


type _Edit = Callable[[str], str | Failure]


async def write_setup(parts: SetupParts, route: RouteChoice, zone: str) -> int:
    """Write the first settings for `route` and `zone`, and give the exit code."""
    refused = _refused_mac(parts.store_dir, zone)
    if refused is not None:
        return _refused_line(parts, refused)
    edit = _first_settings(parts.settings, route, parts.has_key())
    if isinstance(edit, _Refused):
        return _refused_line(parts, edit)
    written = await asyncio.to_thread(_write_settings, parts.settings, edit)
    if written is not None:
        return _refused_line(parts, written)
    config_id = await _in_use(parts.settings, parts.versions())
    if isinstance(config_id, _Refused):
        return _refused_line(parts, config_id)
    saved = write_owner(parts.store_dir, Owner(zone=zone))
    if isinstance(saved, Failure):
        return _refused_line(parts, _Refused("not_saved", saved.message))
    parts.out.write(worked({"route": route, "zone": zone, "config": config_id}))
    return 0


def _refused_mac(store_dir: Path, zone: str) -> _Refused | None:
    # The heartbeat file is written at the service's first tick, and the
    # owner file by set-up or by pairing a phone: either means the
    # settings are no longer the first ones.
    if (store_dir / OWNER_FILE).exists() or (store_dir / HEARTBEAT_FILE).exists():
        return _Refused("already_set_up", ALREADY)
    named = zone_of(zone)
    if isinstance(named, Failure):
        return _Refused("bad_setting", named.message)
    return None


def _first_settings(
    settings: Path, route: RouteChoice, has_key: bool
) -> _Edit | _Refused:
    draft = read_draft(settings)
    if isinstance(draft, str):
        return _Refused("bad_draft", f"Your settings do not load: {draft}")
    record = draft.record
    entries = read_model_behaviour(_settings(record)["models"])
    refused = _refused_choice(route, entries, has_key)
    if refused is not None:
        return refused
    routes = cast(list[JsonObject], _settings(record)["routes"])
    chosen = chosen_routes(routes, chosen_ladder(route, entries))
    # With no key the service does not start while a paid model is named
    # at all, so "this Mac only" leaves the paid models out.
    dropped = [] if has_key else _paid_places(entries)
    after = _with(record, chosen, dropped)
    refused_after = refused_config(after)
    if refused_after is not None:
        return _Refused("bad_draft", refused_after.message)
    return _edit(routes, chosen, dropped)


def _refused_choice(
    route: RouteChoice, entries: Sequence[ModelEntry], has_key: bool
) -> _Refused | None:
    if route in _NEEDS_THIS_MAC and not any(on_this_mac(entry) for entry in entries):
        return _Refused("no_local_model", "Your settings name no model on this Mac.")
    if route not in _NEEDS_PAID:
        return None
    if all(on_this_mac(entry) for entry in entries):
        return _Refused("no_key", "Your settings name no paid model.")
    if not has_key:
        return _Refused(
            "no_key", "No key for the paid model is in the Keychain. Add it first."
        )
    return None


def _paid_places(entries: Sequence[ModelEntry]) -> list[int]:
    # Each paid model's place in the settings' list of models.
    return [index for index, entry in enumerate(entries) if not on_this_mac(entry)]


def _with(
    record: JsonObject, routes: Sequence[JsonObject], dropped: Sequence[int]
) -> JsonObject:
    settings = _settings(record)
    models = cast(list[JsonObject], settings["models"])
    kept = [model for index, model in enumerate(models) if index not in dropped]
    changed = {**settings, "routes": list(routes), "models": kept}
    return {**record, "settings": changed}


def _edit(
    routes: Sequence[JsonObject], chosen: Sequence[JsonObject], dropped: Sequence[int]
) -> _Edit:
    write_routes = routes_edit(routes, chosen)

    def edit(text: str) -> str | Failure:
        changed = write_routes(text)
        # From the last, so each place still names the same model.
        for index in reversed(dropped):
            if isinstance(changed, Failure):
                return changed
            changed = without_entry(changed, _MODELS, index)
        return changed

    return edit


def _write_settings(settings: Path, edit: _Edit) -> _Refused | None:
    try:
        text = settings.read_text(encoding="utf-8")
    except OSError as error:
        return _Refused("not_saved", f"{settings} could not be read: {error.strerror}.")
    changed = edit(text)
    if isinstance(changed, Failure):
        return _Refused(
            "bad_draft", f"Your settings file could not be changed: {changed.message}"
        )
    # Run again after a kill, the file already holds the choice.
    if changed == text:
        return None
    try:
        replace_flushed(settings, changed.encode("utf-8"))
    except OSError as error:
        return _Refused(
            "not_saved", f"{settings} could not be saved: {error.strerror}."
        )
    return None


async def _in_use(settings: Path, stores: VersionStores) -> str | _Refused:
    # The draft is read again from the files just written, as `config use`
    # reads it, so what is put in use is what the files hold.
    draft = read_draft(settings)
    if isinstance(draft, str):
        return _Refused("bad_draft", f"Your settings do not load: {draft}")
    rows = await stores.rollout.rows()
    if isinstance(rows, Failure):
        return _Refused("not_saved", rows.message)
    active = rollout_state(rows).active
    draft_id = config_record_id(draft.record)
    if draft_id == active:
        return draft_id
    config_id = await put_in_use(stores, draft.record, active, FIRST_SETTINGS)
    if isinstance(config_id, Failure):
        return _Refused("not_saved", config_id.message)
    return config_id


def _settings(record: JsonObject) -> JsonObject:
    return cast(JsonObject, record["settings"])


def _refused_line(parts: SetupParts, refused: _Refused) -> int:
    parts.errors.write(refused.message + "\n")
    parts.out.write(failed(refused.reason, refused.message))
    return 1
