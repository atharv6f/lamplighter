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

from collections.abc import Mapping, Sequence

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
from lamplighter.app.draft_in_use import VersionNow, version_now
from lamplighter.app.link.act_runner import ActRow, Plan, Unchanged
from lamplighter.app.link.configs import version_stores
from lamplighter.app.link.context import LinkContext, ReadHandler
from lamplighter.app.link.model_entry import entry_edit, with_model
from lamplighter.app.link.model_tests import chosen_is_tested
from lamplighter.app.link.models import (
    Asked,
    changed,
    entries_of,
    holds_already,
    labels_now,
    models_plan,
    models_rev,
    names_given,
    names_here,
    no_private,
    routes_of,
    use_line,
)
from lamplighter.app.model_downloads import ModelHub
from lamplighter.app.model_settings import LABEL, MODEL_FILE, ModelEntry, YourServer
from lamplighter.ports import Failure, FoundModel, FoundServer, ServerKind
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
    hub = context.own.find(ModelHub)
    rev = await models_rev(context)
    if isinstance(rev, Failure):
        return rev
    return ModelOnAppsReturns(
        apps=tuple(_shown(server, entries, now, memory, hub) for server in found),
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
    no_route = no_private(params.use, routes)
    if no_route is not None:
        return no_route
    fields = entry_fields(server.kind, model, name, parts.memory_bytes)
    label = label_of(model)
    place = _place(server, model)
    asked = Asked(
        params.rev,
        use_line(params.use, name, {name: label, **draft.shown_as}),
        ModelAssignFromAppReturns(model=name, at_pos=0),
    )
    record = with_model(draft, fields)
    chosen = assigned_routes(routes, params.use, name, names_here(entries) | {name})
    # The record does not say where the model is, so an app or a file that
    # only moved is a change of the settings file alone.
    moved = draft.yours.get(name) != place
    if not moved and holds_already(now, draft, record, chosen):
        return Unchanged(asked.result)
    edit = entry_edit({**fields, LABEL: label, **_place_fields(place)})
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
    server: FoundServer,
    entries: Sequence[ModelEntry],
    now: VersionNow,
    memory_bytes: int,
    hub: ModelHub | None,
) -> AppOnThisMac:
    files = hub.downloads if hub and server.kind == "lamplighter" else None
    models: list[AppModel] = []
    for model in server.models:
        entry = _entry_called(entries, server.kind, called(server.kind, model))
        # One in your settings has the name they show it by everywhere else.
        label = None if entry is None else labels_now(now).get(entry.name)
        models.append(
            AppModel(
                name=model.name,
                label=label or label_of(model),
                shown_as=None if entry is None else names_given(now).get(entry.name),
                size_bytes=model.size_bytes,
                unfit=unfit(server.kind, model, memory_bytes),
                model=None if entry is None else entry.name,
                can_delete=files is not None and files.holds(model.name),
            )
        )
    return AppOnThisMac(app=server.kind, state=server.state, models=tuple(models))


READS: Mapping[str, ReadHandler] = {"model.on_apps": model_on_apps}

ACTS: Mapping[str, ActRow] = {
    "model.assign_from_app": ActRow(
        handler=model_assign_from_app, after_save=chosen_is_tested
    ),
}
