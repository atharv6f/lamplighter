"""The capability `models`: your models, whether each answers, and which work uses each.

The models and routes shown are those of the config in use. Choosing
which model does the work that is not private rewrites the models of
each route that is not private in the settings file, and puts the whole
draft in use, as every act on a part of the version in use does
(`draft_act.py`). A choice sets each such route to every model of its
kind, in the settings' order: a ladder ordered or cut by hand is
written whole again, also by the choice it already amounts to.

Expected failures, and what each becomes:
- the models page changed since you read it, a hand edit of the routes
  in between, and a draft that does not load: `changed_since_shown`;
- a choice that needs a model on this Mac when the settings name none:
  `no_local_model`;
- a choice that needs the paid model when the settings name none, or the
  service read no key for it at its start: `no_key`.
Any other failure of a store is a fault.
"""

import hashlib
from collections.abc import Mapping, Sequence
from datetime import timedelta
from typing import cast

from lamplighter.adapters import TomlTable, with_entry
from lamplighter.app.config_record import refused_config
from lamplighter.app.draft_in_use import VersionNow, VersionStores, version_now
from lamplighter.app.link.act_runner import ActRow, Plan, Unchanged
from lamplighter.app.link.configs import version_stores
from lamplighter.app.link.context import LinkContext, MarkOf, ReadHandler
from lamplighter.app.link.draft_act import DraftChange, draft_plan
from lamplighter.app.link.settings_edit import Edit, settings_edit
from lamplighter.app.link.wire_models import ModelsParts
from lamplighter.app.model_settings import ModelEntry, read_model_behaviour
from lamplighter.core import ask_health
from lamplighter.core.link import marked
from lamplighter.core.link.moved_up import runs_moved_up
from lamplighter.core.link.route_choice import route_choice
from lamplighter.ports import (
    EventLog,
    Failure,
    JsonObject,
    canonical_json,
    owner_wire,
    utc_text,
)
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import (
    CollectionName,
    Model,
    ModelChooseParams,
    ModelChooseReturns,
    ModelListParams,
    ModelListReturns,
    RouteChoice,
)

# How far back the page counts the runs that moved up.
MOVED_UP_DAYS = 7
_PRIVATE = "private"
_ROUTES = ("routes",)
_NEEDS_THIS_MAC: frozenset[RouteChoice] = frozenset({"this_mac_only", "this_mac_first"})
_NEEDS_PAID: frozenset[RouteChoice] = frozenset({"this_mac_first", "paid_only"})
# What the reader knows of the models beside the settings: nothing.
_NOT_RUNNING = ModelsParts(health={}, down=lambda: {}, has_key=None)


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
    # The reader has no running service: models without a live reading.
    parts = context.own.find(ModelsParts) or _NOT_RUNNING
    entries = _entries(now.active)
    routes = _routes(now.active)
    since = utc_text(stores.clock.now() - timedelta(days=MOVED_UP_DAYS))
    paid = frozenset(entry.name for entry in entries if not _on_this_mac(entry))
    moved = await _moved_up(context.log, since, paid)
    if isinstance(moved, Failure):
        return moved
    answers = await ask_health(
        parts.health, [entry.name for entry in entries if entry.name in parts.health]
    )
    down = {name: utc_text(at) for name, at in parts.down().items()}
    models = tuple(
        _live(_model(entry, parts.has_key), answers, down) for entry in entries
    )
    return ModelListReturns(
        models=models,
        choice=_choice(entries, routes),
        routes={
            cast(str, route["id"]): tuple(cast(list[str], route["models"]))
            for route in routes
        },
        moved_up=moved,
        rev=_mark(now),
        at_pos=at_pos,
    )


async def model_choose(
    context: LinkContext, params: ModelChooseParams, client: str
) -> Plan | Unchanged | Refusal | Failure:
    """Plan writing the chosen models into the routes not private, then put in use."""
    del client
    stores = version_stores(context)
    now = await version_now(stores)
    if isinstance(now, Failure):
        return now
    if isinstance(now.draft, str):
        return _changed(f"Your draft does not load, so nothing changed: {now.draft}")
    draft = now.draft
    entries = _entries(draft.record)
    refused = _refused_choice(params.choice, entries, context.own.get(ModelsParts))
    if refused is not None:
        return refused
    routes = _routes(draft.record)
    chosen = _chosen_routes(routes, _ladder(params.choice, entries))
    # Your draft and the config in use both hold the choice: nothing to
    # do, and any other change in your draft stays out of use.
    if chosen == routes == _routes(now.active):
        return Unchanged(ModelChooseReturns(at_pos=0))
    if _mark(now) != params.rev:
        return _changed("Your models changed since you looked.")
    after = _with_routes(draft.record, chosen)
    refused_after = refused_config(after)
    if refused_after is not None:
        return _changed(
            f"Your draft with this choice is refused: {refused_after.message}"
        )
    change = DraftChange(
        after=after,
        write=settings_edit(stores.settings, _ROUTES, routes, _edit(routes, chosen)),
        result=ModelChooseReturns(at_pos=0),
        lines=(marked(_choice_line(params.choice), "harness"),),
    )
    return draft_plan(context, now, draft, None, change)


def models_mark(models: Sequence[Model], routes: Sequence[JsonObject]) -> str:
    """Give the mark of the models page: its models and routes, as settings hold them.

    Whether a model answers now, whether the service read a key, and the
    count of runs moved up are the running service's, read at each read,
    and are left out: a choice is never refused only because a server
    stopped or a run moved up while you looked.
    """
    wire = [[owner_wire.to_wire(model) for model in models], list(routes)]
    return hashlib.sha256(canonical_json(wire).encode("utf-8")).hexdigest()


def _mark(now: VersionNow) -> str:
    return models_mark(
        [_model(entry, None) for entry in _entries(now.active)], _routes(now.active)
    )


def _model(entry: ModelEntry, has_key: bool | None) -> Model:
    # The model as the settings hold it, before its live reading.
    local = entry.local
    return Model(
        name=entry.name,
        on_this_mac=_on_this_mac(entry),
        priced=entry.prices is not None,
        weights_hash=None if local is None else local.weights_sha256,
        key_set=None if _on_this_mac(entry) else has_key,
    )


def _live(
    model: Model, answers: Mapping[str, Failure | None], down: Mapping[str, str]
) -> Model:
    # A model this service watches answers when its check gives no failure.
    # One in use but not in the config the service started on has no check.
    if model.name not in answers:
        return model
    return Model(
        name=model.name,
        on_this_mac=model.on_this_mac,
        priced=model.priced,
        up=answers[model.name] is None,
        down_since=down.get(model.name),
        weights_hash=model.weights_hash,
        key_set=model.key_set,
    )


async def _moved_up(log: EventLog, since: str, paid: frozenset[str]) -> int | Failure:
    # Only sessions with an event since then can hold a run started since.
    sessions = await log.sessions(None)
    if isinstance(sessions, Failure):
        return sessions
    count = 0
    for info in sessions:
        if info.last_at < since:
            continue
        events = await log.read(info.session_id, 0)
        if isinstance(events, Failure):
            return events
        count += runs_moved_up(events, since, paid)
    return count


def _refused_choice(
    choice: RouteChoice, entries: Sequence[ModelEntry], parts: ModelsParts
) -> Refusal | None:
    if choice in _NEEDS_THIS_MAC and not any(_on_this_mac(e) for e in entries):
        return refusal("no_local_model", "Your settings name no model on this Mac.")
    if choice not in _NEEDS_PAID:
        return None
    if all(_on_this_mac(entry) for entry in entries):
        return refusal("no_key", "Your settings name no paid model.")
    if not parts.has_key:
        return refusal(
            "no_key",
            "The service read no key for the paid model when it started. Add the"
            " key to the Keychain and start the service again.",
        )
    return None


def _ladder(choice: RouteChoice, entries: Sequence[ModelEntry]) -> list[str]:
    # The models of a route that is not private, in the settings' order:
    # those on this Mac, the paid ones, or the first before the second.
    here = [entry.name for entry in entries if _on_this_mac(entry)]
    paid = [entry.name for entry in entries if not _on_this_mac(entry)]
    if choice == "this_mac_only":
        return here
    if choice == "paid_only":
        return paid
    return [*here, *paid]


def _chosen_routes(routes: Sequence[JsonObject], ladder: list[str]) -> list[JsonObject]:
    return [
        route if route["when"] == _PRIVATE else {**route, "models": list(ladder)}
        for route in routes
    ]


def _edit(routes: Sequence[JsonObject], chosen: Sequence[JsonObject]) -> Edit:
    # Each route the choice changes is written whole, in its place.
    def edit(text: str) -> str | Failure:
        for index, (old, new) in enumerate(zip(routes, chosen, strict=True)):
            if old == new:
                continue
            changed = with_entry(text, _ROUTES, index, cast(TomlTable, new))
            if isinstance(changed, Failure):
                return changed
            text = changed
        return text

    return edit


def _with_routes(record: JsonObject, routes: Sequence[JsonObject]) -> JsonObject:
    settings = cast(JsonObject, record["settings"])
    return {**record, "settings": {**settings, "routes": list(routes)}}


def _entries(record: JsonObject | None) -> tuple[ModelEntry, ...]:
    # Nothing is in use before the first config is: no models to show.
    if record is None:
        return ()
    settings = cast(JsonObject, record["settings"])
    return read_model_behaviour(settings["models"])


def _routes(record: JsonObject | None) -> list[JsonObject]:
    if record is None:
        return []
    settings = cast(JsonObject, record["settings"])
    return list(cast(list[JsonObject], settings["routes"]))


def _choice(
    entries: Sequence[ModelEntry], routes: Sequence[JsonObject]
) -> RouteChoice | None:
    here = frozenset(entry.name for entry in entries if _on_this_mac(entry))
    ladders = [
        cast(list[str], route["models"])
        for route in routes
        if route["when"] != _PRIVATE
    ]
    return route_choice(ladders, here)


def _on_this_mac(entry: ModelEntry) -> bool:
    return entry.profile.stays_on_mac


def _choice_line(choice: RouteChoice) -> str:
    said: Mapping[RouteChoice, str] = {
        "this_mac_only": "Work that is not private uses only the model on this Mac.",
        "this_mac_first": (
            "Work that is not private uses the model on this Mac first, and"
            " moves up to the paid model when it fails."
        ),
        "paid_only": "Work that is not private uses the paid model.",
    }
    return said[choice]


def _changed(why: str) -> Refusal:
    return refusal("changed_since_shown", f"{why} Look again.")


async def _models_rev(context: LinkContext) -> str | Failure:
    stores = context.own.find(VersionStores)
    if stores is None:
        return models_mark((), ())
    now = await version_now(stores)
    if isinstance(now, Failure):
        return now
    return _mark(now)


READS: Mapping[str, ReadHandler] = {"model.list": model_list}

ACTS: Mapping[str, ActRow] = {"model.choose": ActRow(handler=model_choose)}

MARKS: Mapping[CollectionName, MarkOf] = {"models": _models_rev}
