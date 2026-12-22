"""The models already on this Mac: listed, and one set as the main or backup.

They are those of the apps that run models, and the model files in the
folders where such apps keep them, which Lamplighter runs itself.

A model is used by writing it into the settings file and giving it its
place in the routes, both in one act, which then puts the draft in use as
`model.assign` does. A model the settings name already is written again
as the app gives it now, under the name it has, so an app that moved to
another port or window is followed.

Expected failures, and what each becomes:
- the models page changed since you read it, a draft that does not load,
  and an app or a model that is gone: `changed_since_shown`;
- a model that cannot be used, or not for this use: `bad_request`.
Any other failure of a store is a fault.
"""

import tomllib
from collections.abc import Callable, Mapping, Sequence
from typing import Any, cast

from lamplighter.adapters import TomlTable, with_entry
from lamplighter.app.app_models import (
    AppModelsParts,
    called,
    entry_fields,
    file_called,
    found_here,
    free_name,
    label_of,
    unfit,
)
from lamplighter.app.chosen_routes import assigned_routes, models_in_use
from lamplighter.app.config_record import Draft
from lamplighter.app.draft_in_use import version_now
from lamplighter.app.link.act_runner import ActRow, Plan, Unchanged
from lamplighter.app.link.configs import version_stores
from lamplighter.app.link.context import LinkContext, ReadHandler
from lamplighter.app.link.models import (
    Asked,
    changed,
    entries_of,
    holds_already,
    models_plan,
    models_rev,
    names_here,
    routes_of,
    use_line,
)
from lamplighter.app.model_settings import LABEL, MODEL_FILE, ModelEntry, YourServer
from lamplighter.ports import Failure, FoundModel, FoundServer, JsonObject, ServerKind
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import (
    AppModel,
    AppOnThisMac,
    ModelAssignFromAppParams,
    ModelAssignFromAppReturns,
    ModelOnAppsParams,
    ModelOnAppsReturns,
    UnfitReason,
)

_WHY: Mapping[UnfitReason, str] = {
    "not_on_this_mac": "That model does not run on this Mac.",
    "no_tools": "That model can't use tools.",
    "small_window": "That model takes in too little text at once.",
    "too_big": "That model is too big for this Mac.",
    "needs_account": "That model needs a Hugging Face account.",
}
_MODELS = ("models",)


async def model_on_apps(
    context: LinkContext, params: ModelOnAppsParams
) -> ModelOnAppsReturns | Failure:
    """Give each app found, and what it offers with why a model cannot be used."""
    del params
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    now = await version_now(version_stores(context))
    if isinstance(now, Failure):
        return now
    parts = context.own.find(AppModelsParts)
    entries = entries_of(now.active)
    memory = 0 if parts is None else parts.memory_bytes
    found = () if parts is None else await found_here(parts, files_named(entries))
    rev = await models_rev(context)
    if isinstance(rev, Failure):
        return rev
    return ModelOnAppsReturns(
        apps=tuple(_shown(server, entries, memory) for server in found),
        rev=rev,
        at_pos=at_pos,
    )


async def model_assign_from_app(
    context: LinkContext, params: ModelAssignFromAppParams, client: str
) -> Plan | Unchanged | Refusal | Failure:
    """Plan writing the app's model into the settings and its use, then put in use."""
    del client
    now = await version_now(version_stores(context))
    if isinstance(now, Failure):
        return now
    if isinstance(now.draft, str):
        return changed(f"Your draft does not load, so nothing changed: {now.draft}")
    parts = context.own.find(AppModelsParts)
    if parts is None:
        return refusal("not_ready", "This link cannot ask the apps on this Mac.")
    draft = now.draft
    entries = entries_of(draft.record)
    here = await found_here(parts, files_named(entries))
    # A model on its way can be chosen before it is here: a chat waits for it.
    coming = FoundServer("lamplighter", "", "ready", parts.coming())
    found = _find((*here, coming), params.app, params.name)
    if found is None:
        return changed("That app no longer offers that model.")
    server, model = found
    why = unfit(server.kind, model, parts.memory_bytes)
    if why is not None:
        return refusal("bad_request", _WHY[why])
    name = _name_of(entries, server.kind, model)
    routes = routes_of(draft.record)
    if params.use == "backup" and models_in_use(routes).get("main") == name:
        return refusal("bad_request", "The backup model is your main model already.")
    fields = entry_fields(server.kind, model, name, parts.memory_bytes)
    label = label_of(model)
    place = _place(server, model)
    asked = Asked(
        params.rev,
        use_line(params.use, name, {**draft.labels, name: label}),
        ModelAssignFromAppReturns(at_pos=0),
    )
    record = _with_model(draft, fields)
    chosen = assigned_routes(routes, params.use, name, names_here(entries) | {name})
    # The record does not say where the model is, so an app or a file that
    # only moved is a change of the settings file alone.
    moved = draft.yours.get(name) != place
    if not moved and holds_already(now, draft, record, chosen):
        return Unchanged(asked.result)
    edit = _entry_edit({**fields, LABEL: label, **_place_fields(place)})
    return models_plan(context, now, draft, record, chosen, edit, asked)


def _place(server: FoundServer, model: FoundModel) -> YourServer:
    file = model.name if server.kind == "lamplighter" else ""
    return YourServer(server.kind, server.address, file)


def _place_fields(place: YourServer) -> dict[str, str]:
    if place.kind == "lamplighter":
        return {MODEL_FILE: place.file}
    return {"base_url": place.base_url}


def files_named(entries: Sequence[ModelEntry]) -> set[str]:
    """Give what requests call the models that the settings run from a file."""
    return {
        entry.profile.model
        for entry in entries
        if entry.yours is not None and entry.yours.kind == "lamplighter"
    }


def _find(
    servers: Sequence[FoundServer], app: ServerKind, name: str
) -> tuple[FoundServer, FoundModel] | None:
    for server in servers:
        for model in server.models:
            if server.kind == app and model.name == name:
                return server, model
    return None


def entry_for_file(entries: Sequence[ModelEntry], path: str) -> ModelEntry | None:
    """Give the settings' entry that runs the model file, or None for none."""
    return _entry_called(entries, "lamplighter", file_called(path))


def _entry_called(
    entries: Sequence[ModelEntry], app: ServerKind, name: str
) -> ModelEntry | None:
    return next(
        (
            entry
            for entry in entries
            if entry.yours is not None
            and entry.yours.kind == app
            and entry.profile.model == name
        ),
        None,
    )


def _name_of(entries: Sequence[ModelEntry], app: ServerKind, model: FoundModel) -> str:
    entry = _entry_called(entries, app, called(app, model))
    if entry is not None:
        return entry.name
    return free_name(model.label, {entry.name for entry in entries})


def _shown(
    server: FoundServer, entries: Sequence[ModelEntry], memory_bytes: int
) -> AppOnThisMac:
    models: list[AppModel] = []
    for model in server.models:
        entry = _entry_called(entries, server.kind, called(server.kind, model))
        models.append(
            AppModel(
                name=model.name,
                label=label_of(model),
                size_bytes=model.size_bytes,
                unfit=unfit(server.kind, model, memory_bytes),
                model=None if entry is None else entry.name,
            )
        )
    return AppOnThisMac(app=server.kind, state=server.state, models=tuple(models))


def _with_model(draft: Draft, fields: Mapping[str, str | int | bool]) -> JsonObject:
    """Give the draft's record with the model's entry in it, new or written again."""
    settings = cast(JsonObject, draft.record["settings"])
    tables = list(cast(list[JsonObject], settings["models"]))
    at = _place_in(tables, fields["name"])
    tables[at : at + 1] = [dict(fields)]
    return {**draft.record, "settings": {**settings, "models": list(tables)}}


def _entry_edit(
    table: Mapping[str, str | int | bool],
) -> Callable[[str], str | Failure]:
    """Give the edit of a settings file's text that writes the model's entry."""

    def edit(text: str) -> str | Failure:
        tables = cast(list[dict[str, Any]], tomllib.loads(text)["models"])
        at = _place_in(tables, table["name"])
        return with_entry(text, _MODELS, at, cast(TomlTable, dict(table)))

    return edit


def _place_in(tables: Sequence[Mapping[str, Any]], name: object) -> int:
    # One past the last for a model that is not there yet.
    return next(
        (at for at, table in enumerate(tables) if table["name"] == name), len(tables)
    )


READS: Mapping[str, ReadHandler] = {"model.on_apps": model_on_apps}

ACTS: Mapping[str, ActRow] = {
    "model.assign_from_app": ActRow(handler=model_assign_from_app),
}
