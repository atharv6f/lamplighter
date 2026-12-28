"""Reads the settings' list of models and list of routes, and their rules."""

import dataclasses
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal, cast

from lamplighter.adapters import local_address
from lamplighter.app.weights_source import (
    WEIGHTS_PLACE,
    WeightsSource,
    read_weights_source,
)
from lamplighter.core import NamedModel, Prices, Route, RouteWhen
from lamplighter.ports import (
    EFFORTS,
    NAME_PATTERN,
    EffortRange,
    JsonValue,
    ModelProfile,
    as_effort,
    from_plain,
    in_order,
)
from lamplighter.ports import ServerKind as YourServerKind

type Hosted = Literal["anthropic", "openai", "google", "openrouter", "chatgpt"]
type Adapter = Hosted | Literal["ollama", "openai_chat"]
type CountKind = Literal["llama_cpp", "vllm", "none"]
type ServerKind = Literal["llama.cpp", "vllm-metal", "mlx-lm"]

_NAME = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")
_LONGEST_NAME = 40
_LONGEST_MODEL = 200
_LONGEST_LABEL = 60
_HASH = re.compile(r"[0-9a-f]{64}")
_VERSION = re.compile(r"[!-~]{1,100}")
MODELS_FOLDER = "~/lamplighter-models/"
# The count endpoint each server has, so the adapter can count a request
# exactly before it sends it. MLX-LM has none.
_COUNT_OF: dict[ServerKind, CountKind] = {
    "llama.cpp": "llama_cpp",
    "vllm-metal": "vllm",
    "mlx-lm": "none",
}
# The one name `mlx_lm.server` maps to the model it loaded. Any other name
# makes it drop that model and try to download the name.
MLX_MODEL_NAME = "default_model"
_COMMON = frozenset(
    {
        "name",
        "adapter",
        "model",
        "window",
        "max_output",
        "tool_calls",
        "cache_hints",
        "count_error_permille",
        "concurrent_requests",
    }
)
# The adapters that call a provider off this Mac, each named after it.
PROVIDERS: tuple[Hosted, ...] = (
    "anthropic",
    "openai",
    "google",
    "openrouter",
    "chatgpt",
)
# The field of a model at any other provider, which you added an account at.
# Its `adapter` is that account's name, and `api` says how it is called.
API = "api"
CHAT_COMPLETIONS = "chat_completions"
_ONLY_FOR: dict[Adapter, frozenset[str]] = {
    "anthropic": frozenset({"prices"}),
    "openai": frozenset({"prices"}),
    "google": frozenset({"prices"}),
    "openrouter": frozenset({"prices"}),
    # Your plan is paid by the month, so its models have no price.
    "chatgpt": frozenset(),
    "ollama": frozenset(),
    "openai_chat": frozenset({"weights_sha256", "server", "count", "call_markers"}),
}
# The field that says which app runs a model, in place of the fields of a
# server this repo's scripts start: one you run yourself, or Lamplighter
# itself from a file. Ollama has an adapter of its own, which says it already.
APP = "app"
_APPS: tuple[YourServerKind, ...] = ("lm_studio", "llama_cpp", "lamplighter")
# The field with the file of a model that Lamplighter itself runs.
MODEL_FILE = "model_file"
# What a call looks like in the markup of the models people run most, for a
# model whose own markup nobody wrote down.
KNOWN_CALL_MARKERS = ("<tool_call>", "<function=", "<|tool_call", "[TOOL_CALLS]")
# Fields an entry may leave out.
_OPTIONAL: dict[Adapter, frozenset[str]] = {
    "anthropic": frozenset({"images"}),
    "openai": frozenset({"images"}),
    "google": frozenset({"images"}),
    "openrouter": frozenset({"images"}),
    "chatgpt": frozenset({"images"}),
    "ollama": frozenset({"images"}),
    "openai_chat": frozenset({"thinking_cap", "images"}),
}
# How hard a model can be told to think. Any entry may have the two.
EFFORTS_KEY = "efforts"
USUAL_EFFORT = "usual_effort"
_THINKING = frozenset({EFFORTS_KEY, USUAL_EFFORT})
# Where every model sees images. The others offer some that do and some that do
# not, so there an entry has to say so.
_ALL_SEE = frozenset({"anthropic", "openai"})
# The fields of a local model that say where its server or its file is on
# this Mac, not how the model behaves. A stored config leaves them out.
PLACE = frozenset({"base_url", "server_dir", MODEL_FILE})
_SERVER_PLACE = PLACE - {MODEL_FILE}
# The field that says how the app shows a model, such as "Qwen4 35B". It
# changes nothing a run does, so a stored config leaves it out, and
# renaming a model on the page makes no new config.
LABEL = "label"
# The name you gave a model in the app, which only the app shows.
SHOWN_AS = "shown_as"
_SHOWN = (LABEL, SHOWN_AS)
# Only Anthropic is told where to cache. The others find it by themselves.
_MOST_HINTS: dict[Adapter, int] = {
    "anthropic": 4,
    "openai": 0,
    "google": 0,
    "openrouter": 0,
    "chatgpt": 0,
    "ollama": 0,
    "openai_chat": 0,
}
_ROUTE_FIELDS = frozenset({"id", "when", "models"})
_WHEN: tuple[RouteWhen, ...] = ("private", "always")


@dataclass(frozen=True, slots=True)
class LocalServer:
    """What a model entry for a server on this Mac says about that server.

    `base_url` passed the loopback rule and has no `/` at its end. `server`
    is the server's name, a space and its exact version, such as
    `llama.cpp b12826`. `server_dir` is the folder its program is installed
    in, as written, starting with `~/lamplighter-models/`. `count` names the
    server's endpoint for an exact count of a request, or `none`.
    `call_markers` are texts only a tool call in the model's own markup holds.
    `thinking_cap` is how many tokens of thinking the server lets one reply
    have before it makes the model answer, or None for no cap. Only
    llama.cpp takes one. `weights` says where the weights are fetched from
    and kept, when the entry says so. Like `base_url` and `server_dir`, it
    is empty in a stored config's entry.
    """

    base_url: str
    weights_sha256: str
    server: str
    server_dir: str
    count: CountKind
    call_markers: tuple[str, ...]
    thinking_cap: int | None
    weights: WeightsSource | None = None

    @property
    def kind(self) -> ServerKind:
        """Give the server's name without its version."""
        return cast(ServerKind, self.server.split(" ", 1)[0])


@dataclass(frozen=True, slots=True)
class YourServer:
    """The app that runs a model entry's model, one you put on this Mac yourself.

    For an app of your own, nothing here starts it or stops it, and
    `base_url` is as in `LocalServer`. For `lamplighter` it is empty, and
    `file` is the path of the GGUF file, which this product runs while the
    model is in use. What the weights are is your business, so an entry
    holds no hash of them. Both are empty in a stored config's entry.
    """

    kind: YourServerKind
    base_url: str
    file: str = ""


@dataclass(frozen=True, slots=True)
class ModelEntry:
    """One `[[models]]` table of the settings.

    `prices` is set for a hosted model whose prices are known. It is None
    for a local one, which has no prices in the file; `named` gives the core
    prices of 0 for it.
    `local` is set for one on a server that this repo's scripts start, and
    `yours` for one you put on this Mac yourself. `label` is the plain name
    the app shows for it, when the settings file gives one; a stored config
    has none, and gets those of the models on this Mac back with their places.
    `shown_as` is the name you gave it in the app. Nothing a run does or
    keeps has it, so what answered is always told by the model's own name.
    """

    name: str
    profile: ModelProfile
    prices: Prices | None
    local: LocalServer | None
    label: str | None = None
    yours: YourServer | None = None
    shown_as: str | None = None

    @property
    def base_url(self) -> str | None:
        """Give the address of the model's server, or None when it has none.

        A hosted model has none, and nor has one that Lamplighter runs from
        a file, which is reached through a socket of its own.
        """
        server = self.local or self.yours
        return None if server is None else server.base_url or None

    def named(self) -> NamedModel:
        """Give the entry as the core reads it.

        A local model runs on this Mac, so its tokens cost nothing: the core
        gets prices of 0 for it, and its replies are saved with a cost of 0.
        The entry's own `prices` stay None, so the settings' record, and the
        config id made from it, do not change.
        """
        if self.profile.stays_on_mac:
            free = Prices(0, 0, 0, 0)
            return NamedModel(self.name, self.profile, free, self.label)
        return NamedModel(self.name, self.profile, self.prices)


def read_models(tables: object) -> tuple[ModelEntry, ...]:
    """Read the `[[models]]` list, or raise ValueError that names the field."""
    if not isinstance(tables, list) or not tables:
        raise ValueError("the settings need at least one [[models]] table")
    entries = tuple(
        _entry(f"models[{place}]", table)
        for place, table in enumerate(cast(list[object], tables))
    )
    _check_names([entry.name for entry in entries])
    return entries


@dataclass(frozen=True, slots=True)
class ServerPlace:
    """Where one local model is on this Mac: its server's address and folder.

    `weights` is where its weights are fetched from and kept, or None when
    the entry does not say. `server_dir` is empty for a server you run
    yourself. A model that Lamplighter runs from a file has only `file`.
    `label` is no place, and it is here since a stored config leaves it out
    too: this is what fills such a config's local models in.
    """

    base_url: str
    server_dir: str
    weights: WeightsSource | None = None
    file: str = ""
    label: str | None = None


def read_server_places(tables: object) -> dict[str, ServerPlace]:
    """Read where each local model's server is, by the model's name.

    Only `name`, `label`, `adapter`, `app`, the places and the two weights
    fields are read from the `[[models]]` list, each checked as `read_models`
    checks it, so two tables of one name are refused and a local model
    needs its places.
    A hosted model gives nothing, and so does a missing list: the
    config that runs may use hosted models only. Raises ValueError that
    names the field.
    """
    if tables is None:
        return {}
    if not isinstance(tables, list):
        raise ValueError("[[models]] must be a list of tables")
    places: dict[str, ServerPlace] = {}
    names: list[str] = []
    for place, table in enumerate(cast(list[object], tables)):
        where = f"models[{place}]"
        fields = _table(where, table)
        names.append(_name(f"{where}.name", fields.get("name")))
        server = _server_place(where, fields)
        if server is not None:
            label = _shown(where, LABEL, fields[LABEL]) if LABEL in fields else None
            places[names[-1]] = dataclasses.replace(server, label=label)
    _check_names(names)
    return places


def with_server_place(
    entry: ModelEntry, places: Mapping[str, ServerPlace]
) -> ModelEntry:
    """Give a stored config's model entry with its server's place and its label.

    A hosted model's entry is given as it is. Raises ValueError for a
    local model that `places` does not name.
    """
    if not entry.profile.stays_on_mac:
        return entry
    place = places.get(entry.name)
    if place is None:
        raise ValueError(
            f"the config runs the local model {entry.name}, and the settings file"
            " does not say where its server is"
        )
    if entry.yours is not None:
        yours = dataclasses.replace(
            entry.yours, base_url=place.base_url, file=place.file
        )
        return dataclasses.replace(entry, yours=yours, label=place.label)
    assert entry.local is not None, "a model on this Mac names one server"
    local = dataclasses.replace(
        entry.local,
        base_url=place.base_url,
        server_dir=place.server_dir,
        weights=place.weights,
    )
    return dataclasses.replace(entry, local=local, label=place.label)


def _check_names(names: Sequence[str]) -> None:
    for name in names:
        if names.count(name) > 1:
            raise ValueError(f"two [[models]] tables have the name {name!r}")


def read_model_behaviour(tables: object) -> tuple[ModelEntry, ...]:
    """Read a stored config's list of models, or raise ValueError that names the field.

    It is `read_models` for entries that leave out where a local server
    is: an `openai_chat` entry has no `base_url` and no `server_dir`, and
    its `local` holds both as empty text. The rest is checked as the
    settings file is.
    """
    if not isinstance(tables, list) or not tables:
        raise ValueError("the settings need at least one [[models]] table")
    entries: list[ModelEntry] = []
    for place, table in enumerate(cast(list[object], tables)):
        where = f"models[{place}]"
        fields = _table(where, table)
        placed = sorted((PLACE | WEIGHTS_PLACE) & fields.keys())
        if placed:
            raise ValueError(
                f"{where}.{placed[0]} says where a server is, not how it behaves"
            )
        for shown in _SHOWN:
            if shown in fields:
                raise ValueError(
                    f"{where}.{shown} says how the app shows a model,"
                    " not how it behaves"
                )
        entries.append(_behaviour_entry(where, fields))
    _check_names([entry.name for entry in entries])
    return tuple(entries)


def read_routes(tables: object) -> tuple[Route, ...]:
    """Read the `[[routes]]` list, or raise ValueError that names the field."""
    if not isinstance(tables, list) or not tables:
        raise ValueError("the settings need at least one [[routes]] table")
    routes = tuple(
        _route(f"routes[{place}]", table)
        for place, table in enumerate(cast(list[object], tables))
    )
    ids = [route.id for route in routes]
    for route_id in ids:
        if ids.count(route_id) > 1:
            raise ValueError(f"two [[routes]] tables have the id {route_id!r}")
    return routes


def check_table(
    models: Sequence[ModelEntry], routes: Sequence[Route], model_max_output: int
) -> None:
    """Raise ValueError for a rule table no run could follow as written.

    The built-in tools are always on, so every model a route names must take
    tool calls. A model no route names is kept and no run asks it: with
    every run kept on this Mac, the paid model waits there for the day you
    choose it again.
    """
    by_name = {entry.name: entry for entry in models}
    _check_ladders(routes, by_name)
    _check_default_last(routes)
    _check_private(routes, by_name)
    for route in routes:
        for name in route.models:
            profile = by_name[name].profile
            if not profile.tool_calls:
                raise ValueError(
                    f"routes {route.id!r} names {name!r}, which takes no tool"
                    " calls, and the tools are always on"
                )
    # Each call asks for the cap or its model's own most, whichever is less,
    # so the cap may pass a small model's most. A cap above every model's
    # most is a mistake, since no call could ever ask for it.
    largest = max(entry.profile.max_output for entry in models)
    if model_max_output > largest:
        raise ValueError(
            f"run.model_max_output is {model_max_output}, above the largest"
            f" max_output of any model, {largest}"
        )


def _check_ladders(routes: Sequence[Route], by_name: Mapping[str, ModelEntry]) -> None:
    for route in routes:
        for name in route.models:
            if name not in by_name:
                raise ValueError(
                    f"routes {route.id!r} names {name!r}, which no [[models]] table has"
                )


def _check_default_last(routes: Sequence[Route]) -> None:
    # Every run must find a route, so the table ends with one that always holds.
    if routes[-1].when != "always":
        raise ValueError('the last route must have when = "always"')
    for route in routes[:-1]:
        if route.when == "always":
            raise ValueError(
                f'only the last route may have when = "always", not {route.id!r}'
            )


def _check_private(routes: Sequence[Route], by_name: Mapping[str, ModelEntry]) -> None:
    private = [route for route in routes if route.when == "private"]
    if len(private) > 1:
        raise ValueError('only one route may have when = "private"')
    for route in private:
        if not any(by_name[name].profile.stays_on_mac for name in route.models):
            raise ValueError(
                f"routes {route.id!r} is for work kept on this Mac and names no model"
                " that stays on this Mac"
            )


def _entry(where: str, table: object) -> ModelEntry:
    fields = _table(where, table)
    left_out = {*PLACE, *WEIGHTS_PLACE, *_SHOWN}
    behaviour = {k: v for k, v in fields.items() if k not in left_out}
    entry = _behaviour_entry(where, behaviour)
    place = _server_place(where, fields)
    if place is not None:
        entry = with_server_place(entry, {entry.name: place})
    shown = {key: _shown(where, key, fields[key]) for key in _SHOWN if key in fields}
    return dataclasses.replace(entry, **shown)


def _shown(where: str, key: str, value: object) -> str:
    text = _text(f"{where}.{key}", value)
    if not may_be_shown(text):
        raise ValueError(
            f"{where}.{key} must be 1 to 60 printable characters, not only spaces"
        )
    return text


def may_be_shown(text: str) -> bool:
    """Say whether the app can show a model by this name."""
    return len(text) <= _LONGEST_LABEL and text.isprintable() and bool(text.strip())


def _server_place(where: str, fields: Mapping[str, Any]) -> ServerPlace | None:
    # None for a hosted model, which has no server on this Mac.
    adapter = _adapter(where, fields)
    if not adapter_stays_on_mac(adapter):
        placed = sorted((PLACE | WEIGHTS_PLACE) & fields.keys())
        if placed:
            raise ValueError(
                f"{where}.{placed[0]} is not a field of an {adapter} model"
            )
        return None
    if _is_yours(adapter, fields):
        return _your_place(where, fields)
    if MODEL_FILE in fields:
        raise ValueError(f"{where}.{MODEL_FILE} is only for a model with app")
    missing = sorted(_SERVER_PLACE - fields.keys())
    if missing:
        raise ValueError(f"{where}.{missing[0]} is missing")
    return ServerPlace(
        base_url=_base_url(where, fields["base_url"]),
        server_dir=_server_dir(f"{where}.server_dir", fields["server_dir"]),
        weights=read_weights_source(where, fields),
    )


def _is_yours(adapter: str, fields: Mapping[str, Any]) -> bool:
    return adapter == "ollama" or (adapter == "openai_chat" and APP in fields)


def _your_place(where: str, fields: Mapping[str, Any]) -> ServerPlace:
    # Where a server you run yourself is installed is not asked for, and a
    # model run from a file has no server but the one made for it.
    app = fields.get(APP, "ollama")
    needed = MODEL_FILE if app == "lamplighter" else "base_url"
    placed = sorted(((PLACE | WEIGHTS_PLACE) - {needed}) & fields.keys())
    if placed:
        raise ValueError(f"{where}.{placed[0]} is not a field of a model run by {app}")
    if needed not in fields:
        raise ValueError(f"{where}.{needed} is missing")
    if needed == MODEL_FILE:
        file = _model_file(f"{where}.{MODEL_FILE}", fields[MODEL_FILE])
        return ServerPlace(base_url="", server_dir="", file=file)
    return ServerPlace(base_url=_base_url(where, fields["base_url"]), server_dir="")


def _model_file(where: str, value: object) -> str:
    text = _text(where, value)
    if (
        not text.startswith("/")
        or not text.endswith(".gguf")
        or not text.isprintable()
        or ".." in text.split("/")
    ):
        raise ValueError(f"{where} must be the full path of a .gguf file")
    return text


def _your_server(where: str, adapter: str, fields: Mapping[str, Any]) -> YourServer:
    if adapter == "ollama":
        return YourServer("ollama", "")
    for kind in _APPS:
        if fields[APP] == kind:
            return YourServer(kind, "")
    raise ValueError(f"{where}.{APP} must be one of {', '.join(_APPS)}")


def _behaviour_entry(where: str, fields: Mapping[str, Any]) -> ModelEntry:
    # The entry without the two fields that say where a local server is,
    # which are left empty.
    adapter = _adapter(where, fields)
    needed, may_have = _fields_of(adapter, fields)
    for name in fields:
        if name not in needed | may_have:
            raise ValueError(f"{where}.{name} is not a field of an {adapter} model")
    for name in sorted(needed):
        if name not in fields:
            raise ValueError(f"{where}.{name} is missing")
    name = _name(f"{where}.name", fields["name"])
    profile = _profile(where, adapter, fields)
    if not adapter_stays_on_mac(adapter):
        # A provider you added may not say what its models cost.
        priced = "prices" in fields
        prices = _prices(where, fields["prices"]) if priced else None
        return ModelEntry(name, profile, prices, None)
    if _is_yours(adapter, fields):
        yours = _your_server(where, adapter, fields)
        return ModelEntry(name, profile, None, None, yours=yours)
    local = _local(where, fields)
    _check_local_model(where, name, profile.model, local)
    _check_thinking_cap(where, profile.max_output, local)
    return ModelEntry(name, profile, None, local)


def _fields_of(
    adapter: str, fields: Mapping[str, Any]
) -> tuple[frozenset[str], frozenset[str]]:
    """Give the fields the entry needs, and those it may have."""
    if adapter == "openai_chat" and APP in fields:
        return _COMMON | {APP}, _THINKING | {"images"}
    for known, only in _ONLY_FOR.items():
        if adapter == known:
            return _COMMON | only, _THINKING | _OPTIONAL[known]
    return _COMMON | {API}, _THINKING | {"prices", "images"}


def _table(where: str, table: object) -> dict[str, Any]:
    if not isinstance(table, dict):
        raise ValueError(f"{where} is not a table")
    return cast(dict[str, Any], table)


def _adapter(where: str, fields: Mapping[str, Any]) -> str:
    adapter = fields.get("adapter")
    for known in _ONLY_FOR:
        if adapter == known:
            return known
    if API not in fields:
        raise ValueError(
            f"{where}.adapter must be one of {', '.join(_ONLY_FOR)}, or an account"
            f" you added, with {API} = {CHAT_COMPLETIONS!r}"
        )
    if fields[API] != CHAT_COMPLETIONS:
        raise ValueError(f"{where}.{API} must be {CHAT_COMPLETIONS!r}")
    name = _text(f"{where}.adapter", adapter)
    if NAME_PATTERN.fullmatch(name) is None:
        raise ValueError(f"{where}.adapter must be the name of an account")
    return name


def _profile(where: str, adapter: str, fields: Mapping[str, Any]) -> ModelProfile:
    model = _text(f"{where}.model", fields["model"])
    if not 1 <= len(model) <= _LONGEST_MODEL or not model.isprintable():
        raise ValueError(f"{where}.model must be 1 to 200 printable characters")
    window = _whole(f"{where}.window", fields["window"], 1, None)
    max_output = _whole(f"{where}.max_output", fields["max_output"], 1, None)
    if max_output >= window:
        raise ValueError(f"{where}.max_output must be below {where}.window")
    hints = _whole(
        f"{where}.cache_hints", fields["cache_hints"], 0, most_cache_hints(adapter)
    )
    thinking = _thinking(where, fields)
    return ModelProfile(
        adapter=adapter,
        model=model,
        max_output=max_output,
        tool_calls=_flag(f"{where}.tool_calls", fields["tool_calls"]),
        cache_hints=hints,
        count_error_permille=_whole(
            f"{where}.count_error_permille", fields["count_error_permille"], 0, 1000
        ),
        window=window,
        concurrent_requests=_whole(
            f"{where}.concurrent_requests", fields["concurrent_requests"], 1, None
        ),
        stays_on_mac=adapter_stays_on_mac(adapter),
        images=_flag(
            f"{where}.images", fields.get("images", sees_unless_said(adapter))
        ),
        efforts=thinking.efforts,
        usual_effort=thinking.usual,
    )


def _thinking(where: str, fields: Mapping[str, Any]) -> EffortRange:
    given: object = fields.get(EFFORTS_KEY, [])
    if not isinstance(given, list):
        raise ValueError(f"{where}.{EFFORTS_KEY} must be a list")
    listed = cast(list[object], given)
    efforts = in_order([e for e in map(as_effort, listed) if e is not None])
    if list(efforts) != listed or (EFFORTS_KEY in fields and len(efforts) < 2):
        raise ValueError(
            f"{where}.{EFFORTS_KEY} must be two or more of {', '.join(EFFORTS)},"
            " each once and in that order"
        )
    if USUAL_EFFORT not in fields:
        return EffortRange(efforts)
    usual = as_effort(fields[USUAL_EFFORT])
    if usual not in efforts:
        raise ValueError(f"{where}.{USUAL_EFFORT} must be one of {where}.{EFFORTS_KEY}")
    return EffortRange(efforts, usual)


def thinking_fields(thinking: EffortRange) -> dict[str, JsonValue]:
    """Give the fields of an entry for how hard its model can be told to think.

    There are none for a model with no such choice.
    """
    if not thinking.efforts:
        return {}
    usual = {} if thinking.usual is None else {USUAL_EFFORT: thinking.usual}
    return {EFFORTS_KEY: list(thinking.efforts), **usual}


def sees_unless_said(adapter: str) -> bool:
    """Say whether a model sees images when its entry leaves that out."""
    return adapter in _ALL_SEE


def _prices(where: str, value: object) -> Prices:
    # The price of the hour may be left out: a config stored before there was
    # one has none, and must still load.
    given = value
    if isinstance(value, dict):
        given = {"cache_write_hour": None, **cast(dict[str, Any], value)}
    try:
        return from_plain(Prices, cast(Any, given))
    except ValueError as problem:
        raise ValueError(f"{where}.prices: {problem}") from problem


def _local(where: str, fields: Mapping[str, Any]) -> LocalServer:
    weights = _text(f"{where}.weights_sha256", fields["weights_sha256"])
    if _HASH.fullmatch(weights) is None:
        raise ValueError(f"{where}.weights_sha256 must be 64 lowercase hex characters")
    server = _server(f"{where}.server", fields["server"])
    count = _text(f"{where}.count", fields["count"])
    if count != _COUNT_OF[server[0]]:
        raise ValueError(
            f"{where}.count must be {_COUNT_OF[server[0]]!r} for {server[0]}"
        )
    return LocalServer(
        base_url="",
        weights_sha256=weights,
        server=f"{server[0]} {server[1]}",
        server_dir="",
        count=_COUNT_OF[server[0]],
        call_markers=_markers(f"{where}.call_markers", fields["call_markers"]),
        thinking_cap=_thinking_cap(where, fields.get("thinking_cap")),
    )


def _thinking_cap(where: str, value: object) -> int | None:
    if value is None:
        return None
    return _whole(f"{where}.thinking_cap", value, 1, None)


def _base_url(where: str, value: object) -> str:
    address = local_address(_text(f"{where}.base_url", value))
    if address is None:
        raise ValueError(
            f"{where}.base_url must be http://127.0.0.1: and a port, such as"
            " http://127.0.0.1:9931"
        )
    return address


def _server(where: str, value: object) -> tuple[ServerKind, str]:
    text = _text(where, value)
    kind, _, version = text.partition(" ")
    for known in _COUNT_OF:
        if kind == known and _VERSION.fullmatch(version):
            return known, version
    raise ValueError(
        f"{where} must be llama.cpp, vllm-metal or mlx-lm, a space, and the exact"
        " version, such as 'llama.cpp b12826'"
    )


def _server_dir(where: str, value: object) -> str:
    text = _text(where, value)
    rest = text.removeprefix(MODELS_FOLDER)
    parts = rest.split("/")
    if (
        rest == text
        or not rest
        or any(part in ("", ".", "..") for part in parts)
        or not text.isprintable()
    ):
        raise ValueError(f"{where} must be a folder inside {MODELS_FOLDER}")
    return text


def _markers(where: str, value: object) -> tuple[str, ...]:
    if not isinstance(value, list):
        raise ValueError(f"{where} must be a list of texts")
    markers = cast(list[object], value)
    if not all(isinstance(marker, str) and marker for marker in markers):
        raise ValueError(f"{where} must be a list of texts that are not empty")
    return tuple(cast(list[str], markers))


def _check_local_model(where: str, name: str, model: str, local: LocalServer) -> None:
    # The start script gives the server the entry's name as its alias, and
    # MLX-LM maps only one name to the model it loaded.
    want = MLX_MODEL_NAME if local.kind == "mlx-lm" else name
    if model != want:
        raise ValueError(f"{where}.model must be {want!r} for {local.kind}")


def _check_thinking_cap(where: str, max_output: int, local: LocalServer) -> None:
    if local.thinking_cap is None:
        return
    # The start script passes the cap only to llama-server, the one server
    # here that stops thinking at a count of tokens.
    if local.kind != "llama.cpp":
        raise ValueError(f"{where}.thinking_cap is taken only by llama.cpp")
    # The answer comes after the thinking in the same reply, so a cap at or
    # above the reply's own limit would never leave it room.
    if local.thinking_cap >= max_output:
        raise ValueError(f"{where}.thinking_cap must be below {where}.max_output")


def _route(where: str, table: object) -> Route:
    fields = _table(where, table)
    if fields.keys() != _ROUTE_FIELDS:
        raise ValueError(f"{where} needs exactly the fields id, when and models")
    route_id = _name(f"{where}.id", fields["id"])
    when = fields["when"]
    if when not in _WHEN:
        raise ValueError(f'{where}.when must be "private" or "always"')
    ladder = fields["models"]
    if not isinstance(ladder, list) or not ladder:
        raise ValueError(f"{where}.models must list at least one model name")
    names = cast(list[object], ladder)
    if not all(isinstance(name, str) for name in names):
        raise ValueError(f"{where}.models must list model names")
    if len(set(names)) != len(names):
        raise ValueError(f"{where}.models names one model twice")
    return Route(route_id, when, tuple(cast(list[str], names)))


def _name(where: str, value: object) -> str:
    text = _text(where, value)
    if len(text) > _LONGEST_NAME or _NAME.fullmatch(text) is None:
        raise ValueError(
            f"{where} must be 1 to 40 lowercase letters, digits and single hyphens"
        )
    return text


def _text(where: str, value: object) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{where} must be a text")
    return value


def _flag(where: str, value: object) -> bool:
    if not isinstance(value, bool):
        raise ValueError(f"{where} must be true or false")
    return value


def _whole(where: str, value: object, least: int, most: int | None) -> int:
    # bool is a kind of int in Python, and true is not a number here.
    if type(value) is not int:
        raise ValueError(f"{where} must be a whole number")
    if value < least or (most is not None and value > most):
        top = "" if most is None else f" to {most}"
        raise ValueError(f"{where} must be from {least}{top}, not {value}")
    return value


def most_cache_hints(provider: str) -> int:
    """Give how many places to cache a call may name, for a provider's models."""
    return next((most for known, most in _MOST_HINTS.items() if known == provider), 0)


def adapter_stays_on_mac(adapter: str) -> bool:
    """Say whether a model behind `adapter` answers on this Mac.

    Worked out, never read from the settings: only a local server's address
    is checked to be this Mac's own, and these two adapters call one.
    """
    return adapter in ("ollama", "openai_chat")
