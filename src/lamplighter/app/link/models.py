"""The capability `models`: your models, whether each answers, and which work uses each.

The models and routes shown are those of the config in use. Choosing
which model does your work, or setting the model of
one use, rewrites the routes in the settings file, and puts the whole
draft in use, as every act on a part of the version in use does
(`draft_act.py`). A choice sets each route but the private one to every
model of its kind, in the settings' order: a ladder ordered or cut by
hand is written whole again, also by the choice it already amounts to.

Expected failures, and what each becomes:
- the models page changed since you read it, a hand edit of the routes
  in between, a model the settings no longer name, and a draft that does
  not load: `changed_since_shown`;
- a choice that needs a model on this Mac when the settings name none:
  `no_local_model`;
- a choice that needs the paid model when the settings name none, or the
  service holds no key for any, or for the one set: `no_key`;
- a model that cannot have the use it was set for, and a new name for a
  paid model or one that cannot be shown: `bad_request`.
Any other failure of a store is a fault.
"""

import asyncio
import hashlib
from collections.abc import Collection, Mapping, Sequence
from contextlib import suppress
from dataclasses import dataclass
from datetime import timedelta
from typing import cast

from lamplighter.app.app_models import AppModelsParts, servers_here
from lamplighter.app.chosen_routes import (
    PRIVATE,
    ROUTES,
    assigned_routes,
    chosen_ladder,
    chosen_routes,
    kept_models_of,
    models_in_use,
    on_this_mac,
    routes_edit,
)
from lamplighter.app.config_record import Draft, why_refused
from lamplighter.app.draft_in_use import VersionNow, VersionStores, version_now
from lamplighter.app.levels_said import LevelsSaid
from lamplighter.app.link.act_runner import ActRow, Plan, Unchanged, Written
from lamplighter.app.link.configs import VERSION_COLLECTIONS, version_stores
from lamplighter.app.link.context import LinkContext, MarkOf, ReadHandler
from lamplighter.app.link.draft_act import DraftChange, draft_plan
from lamplighter.app.link.model_entry import shown_as_edit
from lamplighter.app.link.recent_sessions import sessions_since
from lamplighter.app.link.settings_edit import Edit, settings_edit
from lamplighter.app.link.wire_models import ModelsParts
from lamplighter.app.model_settings import (
    ModelEntry,
    may_be_shown,
    read_model_behaviour,
)
from lamplighter.app.thinking_levels import with_efforts
from lamplighter.core import QUICK_HEALTH_SECONDS, ask_health
from lamplighter.core.link import marked
from lamplighter.core.link.moved_up import runs_moved_up
from lamplighter.core.link.route_choice import route_choice
from lamplighter.core.thinking import thinking_words
from lamplighter.ports import (
    EventLog,
    Failure,
    JsonObject,
    ModelProfile,
    canonical_json,
    owner_wire,
    utc_text,
)
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import (
    CollectionName,
    Model,
    ModelAssignFromAppReturns,
    ModelAssignFromProviderReturns,
    ModelAssignParams,
    ModelAssignReturns,
    ModelChooseParams,
    ModelChooseReturns,
    ModelListParams,
    ModelListReturns,
    ModelRenameParams,
    ModelRenameReturns,
    ModelUse,
    RouteChoice,
)

# How far back the page counts the runs that moved up.
MOVED_UP_DAYS = 7
# The app draws no model before this read ends, so a slow app is not waited for
# long. An app that hangs is given up on after three seconds, and what the other
# one said is still taken then.
_LEVELS_S = 4.0
_NEEDS_THIS_MAC: frozenset[RouteChoice] = frozenset({"this_mac_only", "this_mac_first"})
_NEEDS_PAID: frozenset[RouteChoice] = frozenset({"this_mac_first", "paid_only"})


async def model_list(
    context: LinkContext, params: ModelListParams
) -> ModelListReturns | Failure:
    """Give the models in use, whether each answers, the routes, and runs moved up."""
    del params
    # The place is read first: what is read after it is at least as new.
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    stores = version_stores(context)
    now = await version_now(stores)
    if isinstance(now, Failure):
        return now
    parts = context.own.get(ModelsParts)
    entries = entries_of(now.active)
    routes = routes_of(now.active)
    in_use = models_in_use(routes)
    kept = kept_models_of(routes, entries)
    since = utc_text(stores.clock.now() - timedelta(days=MOVED_UP_DAYS))
    paid = frozenset(entry.name for entry in entries if not on_this_mac(entry))
    moved = await _moved_up(context.log, since, paid)
    if isinstance(moved, Failure):
        return moved
    health = parts.health()
    watched = [entry.name for entry in entries if entry.name in health]
    answers, said = await asyncio.gather(
        ask_health(health, watched, QUICK_HEALTH_SECONDS), _said(context, entries)
    )
    down = {name: utc_text(at) for name, at in parts.down().items()}
    absent = parts.not_fetched() | parts.without_file()
    models = tuple(
        _live(_model(entry, _key_set(entry, parts), now, said), answers, down, absent)
        for entry in entries
    )
    # One on its way passes its check, since work may wait for it. It answers
    # nothing yet.
    coming = parts.coming()
    can = frozenset(
        entry.name
        for entry, model in zip(entries, models, strict=True)
        if entry.profile.model not in coming and _can_answer(model)
    )
    main = in_use.get("main")
    kept_now = next((name for name in kept if name in can), None)
    return ModelListReturns(
        models=models,
        choice=_choice(entries, routes),
        routes={
            cast(str, route["id"]): tuple(cast(list[str], route["models"]))
            for route in routes
        },
        main=main,
        backup=in_use.get("backup"),
        private=kept[0] if kept else None,
        # What starts on this Mac never moves to a paid model by itself.
        answers_now=kept_now if main in kept else _first_that_can(routes, can),
        private_now=kept_now,
        moved_up=moved,
        rev=_mark(now),
        at_pos=at_pos,
    )


async def model_choose(
    context: LinkContext, params: ModelChooseParams, client: str
) -> Plan | Unchanged | Refusal | Failure:
    """Plan writing the chosen models into the routes, then put in use."""
    del client
    now = await version_now(version_stores(context))
    if isinstance(now, Failure):
        return now
    if isinstance(now.draft, str):
        return changed(f"Your draft does not load, so nothing changed: {now.draft}")
    draft = now.draft
    entries = entries_of(draft.record)
    refused = _refused_choice(params.choice, entries, context.own.get(ModelsParts))
    if refused is not None:
        return refused
    chosen = chosen_routes(
        routes_of(draft.record), chosen_ladder(params.choice, entries)
    )
    asked = Asked(params.rev, _choice_line(params.choice), ModelChooseReturns(at_pos=0))
    return _routes_plan(context, now, draft, chosen, asked)


async def model_assign(
    context: LinkContext, params: ModelAssignParams, client: str
) -> Plan | Unchanged | Refusal | Failure:
    """Plan writing the model of one use into its route, then put in use."""
    del client
    now = await version_now(version_stores(context))
    if isinstance(now, Failure):
        return now
    if isinstance(now.draft, str):
        return changed(f"Your draft does not load, so nothing changed: {now.draft}")
    line = use_line(params.use, params.model, _shown_names(now.draft))
    asked = Asked(params.rev, line, ModelAssignReturns(at_pos=0))
    return named_plan(context, now, now.draft, params.use, params.model, asked)


async def model_rename(
    context: LinkContext, params: ModelRenameParams, client: str
) -> Plan | Refusal | Failure:
    """Plan writing the name the app shows for a model into the settings.

    No run reads it, so nothing is put in use.
    """
    del client
    stores = version_stores(context)
    now = await version_now(stores)
    if isinstance(now, Failure):
        return now
    if isinstance(now.draft, str):
        return changed(f"Your draft does not load, so nothing changed: {now.draft}")
    record = now.draft.record
    entry = next((e for e in entries_of(record) if e.name == params.model), None)
    if entry is None:
        return changed("Your settings no longer name that model.")
    if not on_this_mac(entry):
        return refusal("bad_request", "Only a model on this Mac can be renamed.")
    if params.shown_as is not None and not may_be_shown(params.shown_as):
        return refusal("bad_request", "A model's name has 1 to 60 characters.")
    edit = shown_as_edit(params.model, params.shown_as)
    write_file = settings_edit(stores.settings, ROUTES, routes_of(record), edit)

    async def write() -> ModelRenameReturns | Refusal | Failure:
        stopped = await write_file()
        if stopped is not None:
            return stopped
        context.signals.collections_changed(VERSION_COLLECTIONS)
        return ModelRenameReturns(at_pos=0)

    return Plan(Written(write), state=params.model)


@dataclass(frozen=True, slots=True)
class Asked:
    """What an act on the models was asked with.

    `rev` is the mark you saw, `line` the act's line on a challenge, and
    `result` what it gives. `as_offered` names the models the act adds just
    as an account you added has them.
    """

    rev: str
    line: str
    result: (
        ModelChooseReturns
        | ModelAssignReturns
        | ModelAssignFromAppReturns
        | ModelAssignFromProviderReturns
    )
    as_offered: tuple[str, ...] = ()


def named_plan(
    context: LinkContext,
    now: VersionNow,
    draft: Draft,
    use: ModelUse | None,
    model: str | None,
    asked: Asked,
) -> Plan | Unchanged | Refusal:
    """Plan giving a use to a model the settings name, or to none.

    With no use, the model is only put in use as your draft holds it.
    """
    routes = routes_of(draft.record)
    entries = entries_of(draft.record)
    main = models_in_use(routes).get("main")
    parts = context.own.get(ModelsParts)
    refused = _refused_use(use, model, main, entries, parts)
    if refused is not None:
        return refused
    chosen = assigned_routes(routes, use, model, names_here(entries))
    return _routes_plan(context, now, draft, chosen, asked)


def _routes_plan(
    context: LinkContext,
    now: VersionNow,
    draft: Draft,
    chosen: Sequence[JsonObject],
    asked: Asked,
) -> Plan | Unchanged | Refusal:
    def no_other_edit(text: str) -> str:
        return text

    if holds_already(now, draft, draft.record, chosen):
        return Unchanged(asked.result)
    return models_plan(context, now, draft, draft.record, chosen, no_other_edit, asked)


def models_plan(
    context: LinkContext,
    now: VersionNow,
    draft: Draft,
    record: JsonObject,
    chosen: Sequence[JsonObject],
    edit_models: Edit,
    asked: Asked,
) -> Plan | Refusal:
    """Plan writing the routes `chosen` and what `edit_models` does to the settings.

    `record` is the draft's with its models as `edit_models` leaves them.
    """
    routes = routes_of(draft.record)
    after = with_routes(record, chosen)
    if _mark(now) != asked.rev:
        return changed("Your models changed since you looked.")
    refused = why_refused(after)
    if refused is not None:
        return refusal("bad_request", f"{refused}.")
    change_routes = routes_edit(routes, chosen)

    def edit(text: str) -> str | Failure:
        with_models = edit_models(text)
        if isinstance(with_models, Failure):
            return with_models
        return change_routes(with_models)

    change = DraftChange(
        after=after,
        write=settings_edit(version_stores(context).settings, ROUTES, routes, edit),
        result=asked.result,
        lines=(marked(asked.line, "harness"),),
        not_fetched=context.own.get(ModelsParts).not_fetched(),
        as_offered=asked.as_offered,
    )
    return draft_plan(context, now, draft, None, change)


def holds_already(
    now: VersionNow, draft: Draft, record: JsonObject, chosen: Sequence[JsonObject]
) -> bool:
    """Say whether your draft and the config in use both hold the choice.

    There is nothing to do then, and any other change in your draft stays
    out of use.
    """
    after = with_routes(record, chosen)
    return after == draft.record and chosen == routes_of(now.active)


def models_mark(models: Sequence[Model], routes: Sequence[JsonObject]) -> str:
    """Give the mark of the models page: its models and routes, as settings hold them.

    Whether a model is here and answers now, whether the service holds a
    key, and the count of runs moved up are the running service's, read at
    each read, and are left out: a choice is never refused only because a
    server stopped or a run moved up while you looked.
    """
    wire = [[owner_wire.to_wire(model) for model in models], list(routes)]
    return hashlib.sha256(canonical_json(wire).encode("utf-8")).hexdigest()


def _mark(now: VersionNow) -> str:
    return models_mark(
        # What an app says now is no choice of yours, so it moves no mark.
        [_model(entry, None, now, LevelsSaid()) for entry in entries_of(now.active)],
        routes_of(now.active),
    )


def labels_now(now: VersionNow) -> Mapping[str, str]:
    """Give each model's own name in plain words, by its name in the settings."""
    # The names to show come from your settings file, since a stored config
    # leaves them out. A draft that does not load gives none, and the app
    # shows each model by its name in the settings.
    return {} if isinstance(now.draft, str) else now.draft.labels


def _shown_names(draft: Draft) -> Mapping[str, str]:
    return {**draft.labels, **draft.shown_as}


def names_given(now: VersionNow) -> Mapping[str, str]:
    """Give the name you gave each model you renamed, by its name in the settings."""
    return {} if isinstance(now.draft, str) else now.draft.shown_as


def _key_set(entry: ModelEntry, parts: ModelsParts) -> bool | None:
    # A model on this Mac takes no key, and the service holds none under its
    # adapter's name, so asking for one would fail.
    return None if on_this_mac(entry) else parts.has_key(entry.profile.adapter)


async def _said(context: LinkContext, entries: Sequence[ModelEntry]) -> LevelsSaid:
    # An app is asked here only while it has said nothing yet and an entry in
    # use needs it. Without its answer the models are listed all the same.
    parts = context.own.find(AppModelsParts)
    if parts is None:
        return LevelsSaid()
    if parts.said.lacks(entries):
        with suppress(TimeoutError):
            async with asyncio.timeout(_LEVELS_S):
                await servers_here(parts)
    return parts.said


def _profile(entry: ModelEntry, now: VersionNow, said: LevelsSaid) -> ModelProfile:
    # A stored config leaves out where a model on this Mac is kept, which may
    # be all that tells which model it is. A run has that from your settings,
    # so what they say of its levels is what a run goes by.
    levels = said.levels(entry)
    if not levels.efforts and not isinstance(now.draft, str):
        levels = now.draft.levels.get(entry.name, levels)
    return with_efforts(entry.profile, levels)


def _model(
    entry: ModelEntry, key_set: bool | None, now: VersionNow, said: LevelsSaid
) -> Model:
    # The model as the settings hold it, before its live reading.
    local = entry.local
    return Model(
        name=entry.name,
        label=labels_now(now).get(entry.name),
        shown_as=names_given(now).get(entry.name),
        on_this_mac=on_this_mac(entry),
        priced=entry.prices is not None,
        weights_hash=None if local is None else local.weights_sha256,
        key_set=key_set,
        images=entry.profile.images,
        window=entry.profile.window if on_this_mac(entry) else None,
        thinking=thinking_words(_profile(entry, now, said)),
        app=None if entry.yours is None else entry.yours.kind,
    )


def _live(
    model: Model,
    answers: Mapping[str, Failure | None],
    down: Mapping[str, str],
    absent: frozenset[str],
) -> Model:
    # A model this service watches answers when its check gives no failure.
    # One that no run calls now has no check.
    watched = model.name in answers
    return Model(
        name=model.name,
        label=model.label,
        shown_as=model.shown_as,
        on_this_mac=model.on_this_mac,
        priced=model.priced,
        here=model.name not in absent if model.on_this_mac else None,
        up=answers[model.name] is None if watched else None,
        down_since=down.get(model.name),
        weights_hash=model.weights_hash,
        key_set=model.key_set,
        images=model.images,
        window=model.window,
        thinking=model.thinking,
        app=model.app,
    )


def _can_answer(model: Model) -> bool:
    if model.on_this_mac:
        return model.up is True and model.here is True
    return model.key_set is not False


def _first_that_can(routes: Sequence[JsonObject], can: Collection[str]) -> str | None:
    # As a run picks its model: the first on the ladder that is up. The
    # route of private work has its own.
    ladders = [
        cast(list[str], route["models"]) for route in routes if route["when"] != PRIVATE
    ]
    return next((name for ladder in ladders for name in ladder if name in can), None)


async def _moved_up(log: EventLog, since: str, paid: frozenset[str]) -> int | Failure:
    sessions = await sessions_since(log, since)
    if isinstance(sessions, Failure):
        return sessions
    return sum(runs_moved_up(events, since, paid) for events in sessions)


def _refused_choice(
    choice: RouteChoice, entries: Sequence[ModelEntry], parts: ModelsParts
) -> Refusal | None:
    if choice in _NEEDS_THIS_MAC and not any(on_this_mac(e) for e in entries):
        return refusal("no_local_model", "Your settings name no model on this Mac.")
    if choice not in _NEEDS_PAID:
        return None
    paid = [entry.profile.adapter for entry in entries if not on_this_mac(entry)]
    if not paid:
        return refusal("no_key", "Your settings name no paid model.")
    if not any(parts.has_key(provider) for provider in paid):
        return refusal("no_key", "There is no API key for a paid model. Add one first.")
    return None


def _refused_use(
    use: ModelUse | None,
    model: str | None,
    main: str | None,
    entries: Sequence[ModelEntry],
    parts: ModelsParts,
) -> Refusal | None:
    if model is None:
        if use == "backup":
            return None
        return refusal("bad_request", "Only the backup model can be none.")
    entry = next((entry for entry in entries if entry.name == model), None)
    if entry is None:
        return changed("Your settings no longer name that model.")
    if use == "backup" and model == main:
        return refusal("bad_request", "The backup model is your main model already.")
    if on_this_mac(entry):
        return None
    if not parts.has_key(entry.profile.adapter):
        return refusal("no_key", "There is no API key for that model. Add one first.")
    return None


def names_here(entries: Sequence[ModelEntry]) -> frozenset[str]:
    """Give the names of the entries' models that run on this Mac."""
    return frozenset(entry.name for entry in entries if on_this_mac(entry))


def with_routes(record: JsonObject, routes: Sequence[JsonObject]) -> JsonObject:
    """Give a config record with these routes."""
    settings = cast(JsonObject, record["settings"])
    return {**record, "settings": {**settings, "routes": list(routes)}}


def entries_of(record: JsonObject | None) -> tuple[ModelEntry, ...]:
    """Give a config record's models, or none for no record."""
    # Nothing is in use before the first config is: no models to show.
    if record is None:
        return ()
    settings = cast(JsonObject, record["settings"])
    return read_model_behaviour(settings["models"])


def routes_of(record: JsonObject | None) -> list[JsonObject]:
    """Give a config record's routes, or none for no record."""
    if record is None:
        return []
    settings = cast(JsonObject, record["settings"])
    return list(cast(list[JsonObject], settings["routes"]))


def _choice(
    entries: Sequence[ModelEntry], routes: Sequence[JsonObject]
) -> RouteChoice | None:
    here = frozenset(entry.name for entry in entries if on_this_mac(entry))
    ladders = [
        cast(list[str], route["models"]) for route in routes if route["when"] != PRIVATE
    ]
    return route_choice(ladders, here)


def _choice_line(choice: RouteChoice) -> str:
    said: Mapping[RouteChoice, str] = {
        "this_mac_only": "Chats and jobs use only the model on this Mac.",
        "this_mac_first": (
            "Chats and jobs use the model on this Mac first, and"
            " can go on with the paid model when it fails."
        ),
        "paid_only": "Chats and jobs use the paid model.",
    }
    return said[choice]


def use_line(use: ModelUse | None, model: str | None, labels: Mapping[str, str]) -> str:
    """Say what setting `model` for `use` does, with the name each is shown by."""
    if model is None:
        return "No model takes over when your main model cannot finish."
    name = labels.get(model, model)
    if use is None:
        return f"{name} is added to your models."
    said: Mapping[ModelUse, str] = {
        "main": f"Chats and jobs start on {name}.",
        "backup": f"{name} takes over when your main model cannot finish.",
    }
    return said[use]


def changed(why: str) -> Refusal:
    """Give the refusal of an act on something that is no longer as you saw it."""
    return refusal("changed_since_shown", f"{why} Look again.")


async def models_rev(context: LinkContext) -> str | Failure:
    """Give the mark of the models page now."""
    stores = context.own.find(VersionStores)
    if stores is None:
        return models_mark((), ())
    now = await version_now(stores, context.draft)
    if isinstance(now, Failure):
        return now
    return _mark(now)


READS: Mapping[str, ReadHandler] = {"model.list": model_list}

ACTS: Mapping[str, ActRow] = {
    "model.choose": ActRow(handler=model_choose),
    "model.assign": ActRow(handler=model_assign),
    "model.rename": ActRow(handler=model_rename),
}

MARKS: Mapping[CollectionName, MarkOf] = {"models": models_rev}
