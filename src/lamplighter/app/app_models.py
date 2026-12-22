"""Turns a model that another app on this Mac offers into an entry of the settings."""

import re
from collections.abc import Collection
from dataclasses import dataclass

from lamplighter.app.model_settings import APP
from lamplighter.ports import FoundModel, ModelServers, ServerKind
from lamplighter.ports.owner_records import UnfitReason

_GIB = 1024**3
# A window's memory grows with its length and comes on top of the weights.
# 65,536 tokens beside a 20 GB model fit a Mac of 64 GB, as this repo's own
# local model was measured there, and a smaller Mac gets half.
_MUCH_MEMORY = 48 * _GIB
_WIDE, _NARROW = 65_536, 32_768
# Below this the instructions and the tools leave too little for the work.
_LEAST_WINDOW = 16_384
_LONGEST_NAME = 40
_LONGEST_LABEL = 60


@dataclass(frozen=True)
class AppModelsParts:
    """What finds the models of other apps, and the Mac's memory in bytes."""

    servers: ModelServers
    memory_bytes: int


def unfit(model: FoundModel) -> UnfitReason | None:
    """Give why a model cannot be used, or None for one that can."""
    if not model.on_this_mac:
        return "not_on_this_mac"
    if model.tools is not True:
        return "no_tools"
    if model.window is None or model.window < _LEAST_WINDOW:
        return "small_window"
    return None


def window_for(kind: ServerKind, most: int, memory_bytes: int) -> int:
    """Give the window to run a model with, which can take `most` tokens."""
    if kind == "llama_cpp":
        # It was started with this window, and no request can change it.
        return most
    return min(most, _WIDE if memory_bytes >= _MUCH_MEMORY else _NARROW)


def entry_fields(
    kind: ServerKind, model: FoundModel, name: str, memory_bytes: int
) -> dict[str, str | int | bool]:
    """Give the settings of a fit model, under `name`, without its address and label."""
    assert model.window is not None, "a model whose window is not known is not fit"
    window = window_for(kind, model.window, memory_bytes)
    served: dict[str, str | int | bool] = (
        {"adapter": "ollama"}
        if kind == "ollama"
        else {"adapter": "openai_chat", APP: kind}
    )
    return {
        "name": name,
        **served,
        "model": model.name,
        "window": window,
        # The rest of the window is for what the model reads.
        "max_output": min(16_000, window // 4),
        "tool_calls": True,
        "cache_hints": 0,
        "count_error_permille": 0,
        # One at a time: each more needs a window's memory of its own.
        "concurrent_requests": 1,
    }


def label_of(model: FoundModel) -> str:
    """Give the name to show for a model, as the settings take one."""
    shown = "".join(c for c in model.label if c.isprintable()).strip()
    return shown[:_LONGEST_LABEL].strip() or "Unnamed model"


def free_name(label: str, taken: Collection[str]) -> str:
    """Give a name for the settings made from `label`, one that no model has yet."""
    words = re.sub(r"[^a-z0-9]+", "-", label.lower()).strip("-") or "model"
    name, more = words[:_LONGEST_NAME].strip("-"), 1
    while name in taken:
        more += 1
        end = f"-{more}"
        name = words[: _LONGEST_NAME - len(end)].strip("-") + end
    return name
