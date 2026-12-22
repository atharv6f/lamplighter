"""Reads what each kind of model server says about its models."""

from collections.abc import Mapping
from typing import Any

from lamplighter.adapters.wire_json import (
    as_object,
    list_or_empty,
    object_or_empty,
    text_in,
    whole_or_none,
)
from lamplighter.ports import FoundModel


def ollama_models(answer: dict[str, Any]) -> tuple[FoundModel, ...]:
    """Read `GET /api/tags`. A cloud model names the computer that runs it.

    An Ollama too old to list what a model can do says nothing of its tools
    and its window, so both are None.
    """
    models: list[FoundModel] = []
    for entry in map(as_object, list_or_empty(answer.get("models"))):
        can = entry.get("capabilities")
        if can is not None and "completion" not in list_or_empty(can):
            continue
        name = text_in(entry, "name")
        away = entry.get("remote_host") or entry.get("remote_model")
        details = object_or_empty(entry.get("details"))
        models.append(
            FoundModel(
                name=name,
                label=name.removesuffix(":latest"),
                size_bytes=None if away else whole_or_none(entry, "size"),
                window=whole_or_none(details, "context_length"),
                tools=None if can is None else "tools" in list_or_empty(can),
                on_this_mac=not away,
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
        tools = object_or_empty(entry.get("capabilities")).get("trained_for_tool_use")
        models.append(
            FoundModel(
                name=key,
                label=text_in(entry, "display_name"),
                size_bytes=whole_or_none(entry, "size_bytes"),
                window=whole_or_none(entry, "max_context_length"),
                tools=tools if isinstance(tools, bool) else None,
                # A model its command did not name is not shown to be here.
                on_this_mac=known.get(key) is False,
            )
        )
    return tuple(models)


def llama_cpp_models(
    listed: dict[str, Any], props: dict[str, Any], calls_out: bool
) -> tuple[FoundModel, ...]:
    """Read `GET /v1/models` and `GET /props`.

    The window is fixed when llama.cpp starts, so it is what the server
    runs with now and not the most the model could take. One started on a
    folder of models tells neither the window nor the tools of a model.
    """
    of_one = props.get("role") != "router"
    settings = object_or_empty(props.get("default_generation_settings"))
    caps = object_or_empty(props.get("chat_template_caps"))
    tools = caps.get("supports_tool_calls")
    models: list[FoundModel] = []
    for entry in map(as_object, list_or_empty(listed.get("data"))):
        name = text_in(entry, "id")
        models.append(
            FoundModel(
                name=name,
                label=name.rsplit("/", 1)[-1].removesuffix(".gguf"),
                size_bytes=whole_or_none(object_or_empty(entry.get("meta")), "size"),
                window=whole_or_none(settings, "n_ctx") if of_one else None,
                tools=tools if of_one and isinstance(tools, bool) else None,
                # Its work can be sent to other computers as it runs.
                on_this_mac=not calls_out,
            )
        )
    return tuple(models)
