"""The models of other apps on this Mac: listed, and one set as the main or backup.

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
    entry_fields,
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
    models_plan,
    models_rev,
    names_here,
    routes_of,
    use_line,
)
from lamplighter.app.model_settings import LABEL, ModelEntry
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
    found = () if parts is None else await parts.servers.look()
    rev = await models_rev(context)
    if isinstance(rev, Failure):
        return rev
    entries = entries_of(now.active)
    return ModelOnAppsReturns(
        apps=tuple(_shown(server, entries) for server in found),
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
    found = _find(await parts.servers.look(), params.app, params.name)
    if found is None:
        return changed("That app no longer offers that model.")
    server, model = found
    why = unfit(model)
    if why is not None:
        return refusal("bad_request", _WHY[why])
    draft = now.draft
    entries = entries_of(draft.record)
    name = _name_of(entries, server.kind, model)
    routes = routes_of(draft.record)
    if params.use == "backup" and models_in_use(routes).get("main") == name:
        return refusal("bad_request", "The backup model is your main model already.")
    fields = entry_fields(server.kind, model, name, parts.memory_bytes)
    place = {LABEL: label_of(model), "base_url": server.address}
    asked = Asked(
        params.rev,
        use_line(params.use, name, {**draft.labels, name: place[LABEL]}),
        ModelAssignFromAppReturns(at_pos=0),
    )
    return models_plan(
        context,
        now,
        draft,
        _with_model(draft, fields),
        assigned_routes(routes, params.use, name, names_here(entries) | {name}),
        _entry_edit({**fields, **place}),
        asked,
    )


def _find(
    servers: Sequence[FoundServer], app: ServerKind, name: str
) -> tuple[FoundServer, FoundModel] | None:
    for server in servers:
        for model in server.models:
            if server.kind == app and model.name == name:
                return server, model
    return None


def _entry_for(
    entries: Sequence[ModelEntry], app: ServerKind, model: FoundModel
) -> ModelEntry | None:
    return next(
        (
            entry
            for entry in entries
            if entry.yours is not None
            and entry.yours.kind == app
            and entry.profile.model == model.name
        ),
        None,
    )


def _name_of(entries: Sequence[ModelEntry], app: ServerKind, model: FoundModel) -> str:
    entry = _entry_for(entries, app, model)
    if entry is not None:
        return entry.name
    return free_name(model.label, {entry.name for entry in entries})


def _shown(server: FoundServer, entries: Sequence[ModelEntry]) -> AppOnThisMac:
    models: list[AppModel] = []
    for model in server.models:
        entry = _entry_for(entries, server.kind, model)
        models.append(
            AppModel(
                name=model.name,
                label=label_of(model),
                size_bytes=model.size_bytes,
                unfit=unfit(model),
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
