"""Reads what each kind of model server says about its models."""

from collections.abc import Mapping
from pathlib import PurePath
from typing import Any

from lamplighter.adapters.model_file_names import SUFFIX, named, tagged
from lamplighter.adapters.wire_json import (
    as_object,
    list_or_empty,
    object_or_empty,
    text_in,
    whole_or_none,
)
from lamplighter.ports import Effort, EffortRange, FoundModel, as_effort, in_order

# What a model that can only think or not think is told, for either.
_ON_OR_OFF: tuple[Effort, Effort] = ("none", "high")


def ollama_models(answer: dict[str, Any]) -> tuple[FoundModel, ...]:
    """Read `GET /api/tags`. A cloud model names the computer that runs it.

    An Ollama too old to list what a model can do says nothing of its tools
    and its window, so both are None.
    """
    models: list[FoundModel] = []
    for entry in map(as_object, list_or_empty(answer.get("models"))):
        said = entry.get("capabilities")
        can = None if said is None else list_or_empty(said)
        if can is not None and "completion" not in can:
            continue
        name = text_in(entry, "name")
        away = entry.get("remote_host") or entry.get("remote_model")
        details = object_or_empty(entry.get("details"))
        models.append(
            FoundModel(
                name=name,
                label=tagged(name.removesuffix(":latest")),
                size_bytes=None if away else whole_or_none(entry, "size"),
                window=whole_or_none(details, "context_length"),
                tools=None if can is None else "tools" in can,
                on_this_mac=not away,
                images=None if can is None else "vision" in can,
            )
        )
    return tuple(models)


def lm_studio_models(
    answer: dict[str, Any], linked: Mapping[str, bool] | None
) -> tuple[FoundModel, ...]:
    """Read `GET /api/v1/models`, with which models another computer runs."""
    known: Mapping[str, bool] = {} if linked is None else linked
    models: list[FoundModel] = []
    for entry in map(as_object, list_or_empty(answer.get("models"))):
        if entry.get("type") != "llm":
            continue
        key = text_in(entry, "key")
        can = object_or_empty(entry.get("capabilities"))
        models.append(
            FoundModel(
                name=key,
                label=text_in(entry, "display_name"),
                size_bytes=whole_or_none(entry, "size_bytes"),
                window=whole_or_none(entry, "max_context_length"),
                tools=_flag(can, "trained_for_tool_use"),
                # A model its command did not name is not shown to be here.
                on_this_mac=known.get(key) is False,
                images=_flag(can, "vision"),
                thinking=_range(
                    object_or_empty(can.get("reasoning")), "allowed_options"
                ),
            )
        )
    return tuple(models)


def ollama_thinking(shown: dict[str, Any]) -> EffortRange:
    """Read how hard a model can be told to think from `POST /api/show`.

    An Ollama too old to say, and a model that cannot think, both give none.
    """
    return _range(object_or_empty(shown.get("thinking")), "values")


def llama_cpp_models(
    listed: dict[str, Any], props: dict[str, Any], calls_out: bool
) -> tuple[FoundModel, ...]:
    """Read `GET /v1/models` and `GET /props`.

    The window is fixed when llama.cpp starts, so it is what the server
    runs with now and not the most the model could take. The name to show
    is its file's: the one in a request can be any word the server was
    started with, such as `local`. One started on a folder of models tells
    of no model its file, its window or what it can do.
    """
    of_one = props.get("role") != "router"
    settings = object_or_empty(props.get("default_generation_settings"))
    caps = object_or_empty(props.get("chat_template_caps"))
    tools = _flag(caps, "supports_tool_calls")
    images = _flag(object_or_empty(props.get("modalities")), "vision")
    # It never says which of them its template uses when told nothing.
    thinking = _range(caps, "reasoning_effort_levels")
    file = props.get("model_path") if of_one else None
    models: list[FoundModel] = []
    for entry in map(as_object, list_or_empty(listed.get("data"))):
        name = text_in(entry, "id")
        models.append(
            FoundModel(
                name=name,
                label=_shown(name if file is None else str(file)),
                size_bytes=whole_or_none(object_or_empty(entry.get("meta")), "size"),
                window=whole_or_none(settings, "n_ctx") if of_one else None,
                tools=tools if of_one else None,
                # Its work can be sent to other computers as it runs.
                on_this_mac=not calls_out,
                images=images if of_one else None,
                thinking=thinking if of_one else EffortRange(),
            )
        )
    return tuple(models)


def _shown(called: str) -> str:
    # A name that is no file's may hold a dot of its own, as in `Qwen2.5-7B`.
    return named(PurePath(called))[0] if called.endswith(SUFFIX) else tagged(called)


def _range(said: dict[str, Any], levels: str) -> EffortRange:
    """Read a model's levels under `levels`, and its usual one under `default`.

    A level is a word, or a yes or no for a model that can only think or not. A
    word this repo does not know is passed over.
    """
    given = map(_level, list_or_empty(said.get(levels)))
    efforts = in_order([effort for effort in given if effort is not None])
    usual = _level(said.get("default"))
    if efforts == _ON_OR_OFF and usual != "high":
        # It can be told to think, and nothing says how hard "on" is.
        return EffortRange()
    return EffortRange(efforts, usual if usual in efforts else None)


def _level(value: object) -> Effort | None:
    if value is False or value == "off":
        return "none"
    return "high" if value is True or value == "on" else as_effort(value)


def _flag(said: dict[str, Any], name: str) -> bool | None:
    value = said.get(name)
    return value if isinstance(value, bool) else None
