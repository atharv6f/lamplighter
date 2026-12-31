"""Turns a model that is on this Mac already into an entry of the settings."""

import asyncio
import re
from collections.abc import Callable, Collection
from dataclasses import dataclass, field
from pathlib import Path

from lamplighter.app.hub_models import HubModel
from lamplighter.app.levels_said import LevelsSaid
from lamplighter.app.model_settings import APP, thinking_fields
from lamplighter.app.thinking_levels import levels_here
from lamplighter.app.window_share import LEAST_WINDOW, reply_share
from lamplighter.ports import (
    FoundModel,
    FoundServer,
    JsonValue,
    ModelServers,
    ServerKind,
)
from lamplighter.ports.owner_records import UnfitReason

_GIB = 1024**3
# A window's memory grows with its length and comes on top of the weights.
# 65,536 tokens beside a 20 GB model fit a Mac of 64 GB, as this repo's own
# local model was measured there, and a smaller Mac gets half.
_MUCH_MEMORY = 48 * _GIB
_WIDE, _NARROW = 65_536, 32_768
# The most of the Mac's memory a model's weights may take, in percent. What
# stays on the disk while the model runs is not counted. The
# rest is for its window, for macOS and for what else is open: 41 GB of
# weights on a Mac of 64 GB, where this repo's own limit for a whole model
# server is 44.
_MOST_PERCENT = 60
# No app says how much a model can write at once, and this is the most that the
# shipped settings let one call ask for.
_MOST_OUTPUT = 16_000
_LONGEST_NAME = 40
_LONGEST_LABEL = 60
_LONGEST_CALLED = 200


def none_downloaded() -> tuple[FoundModel, ...]:
    """Say no model is on its way, for a service that downloads none."""
    return ()


@dataclass(frozen=True)
class AppModelsParts:
    """What finds the models on this Mac, and the Mac's memory in bytes.

    `files` gives the model files in the folders where apps keep them, and
    `of_lm_studio` is which of those folders are LM Studio's. `coming` gives
    the models being downloaded, as they will be found once here. `said`
    keeps what the apps say of how hard their models can be told to think.
    """

    servers: ModelServers
    files: Callable[[], tuple[FoundModel, ...]]
    of_lm_studio: tuple[Path, ...]
    memory_bytes: int
    coming: Callable[[], tuple[FoundModel, ...]] = none_downloaded
    said: LevelsSaid = field(default_factory=LevelsSaid)


async def servers_here(parts: AppModelsParts) -> tuple[FoundServer, ...]:
    """Give each app there now, and keep what it says of its models' thinking."""
    servers = await parts.servers.look()
    for server in servers:
        if server.state == "ready":
            levels = {
                called(server.kind, model): levels_here(server.kind, model)
                for model in server.models
            }
            parts.said.hear(server.kind, levels)
    return servers


async def found_here(
    parts: AppModelsParts, in_use: Collection[str]
) -> tuple[FoundServer, ...]:
    """Give each app's models, then the files, which stand as an app of their own.

    A file that is there twice is given once: the settings name a model by
    its file's name, without the folder. While LM Studio lists its models
    itself, their files are left out too, but for one that is `in_use`.
    """
    servers, files = await asyncio.gather(
        servers_here(parts), asyncio.to_thread(parts.files)
    )
    listed = any(s.kind == "lm_studio" and s.state == "ready" for s in servers)
    twice = parts.of_lm_studio if listed else ()
    kept: dict[str, FoundModel] = {}
    for file in files:
        name = called("lamplighter", file)
        if name in in_use or not any(map(Path(file.name).is_relative_to, twice)):
            kept.setdefault(name, file)
    if not kept:
        return servers
    return (*servers, FoundServer("lamplighter", "", "ready", tuple(kept.values())))


def unfit(kind: ServerKind, model: FoundModel, memory_bytes: int) -> UnfitReason | None:
    """Give why a model cannot be used, or None for one that can."""
    if not model.on_this_mac:
        return "not_on_this_mac"
    if model.tools is not True:
        return "no_tools"
    if model.window is None or model.window < LEAST_WINDOW:
        return "small_window"
    # A llama.cpp server of yours has its model in memory already.
    if kind != "llama_cpp" and _too_big(
        model.size_bytes, model.table_bytes, memory_bytes
    ):
        return "too_big"
    return None


def offer_unfit(model: HubModel, memory_bytes: int) -> UnfitReason | None:
    """Give why a model on Hugging Face could not be used here, or None.

    One whose window is not said there may still turn out too small.
    """
    if model.needs_account:
        return "needs_account"
    if not model.tools:
        return "no_tools"
    if model.window is not None and model.window < LEAST_WINDOW:
        return "small_window"
    big = _too_big(model.size_bytes, model.table_bytes, memory_bytes)
    return "too_big" if big else None


def _too_big(size_bytes: int | None, table_bytes: int, memory_bytes: int) -> bool:
    if size_bytes is None:
        return False
    return (size_bytes - table_bytes) * 100 > memory_bytes * _MOST_PERCENT


def window_for(kind: ServerKind, most: int, memory_bytes: int) -> int:
    """Give the window to run a model with, which can take `most` tokens."""
    if kind == "llama_cpp":
        # It was started with this window, and no request can change it.
        return most
    return min(most, _WIDE if memory_bytes >= _MUCH_MEMORY else _NARROW)


def entry_fields(
    kind: ServerKind, model: FoundModel, name: str, memory_bytes: int
) -> dict[str, JsonValue]:
    """Give the settings of a fit model, under `name`, without its address and label."""
    assert model.window is not None, "a model whose window is not known is not fit"
    window = window_for(kind, model.window, memory_bytes)
    served: dict[str, JsonValue] = (
        {"adapter": "ollama"}
        if kind == "ollama"
        else {"adapter": "openai_chat", APP: kind}
    )
    # A model that does not see, or does not say, has no such line.
    sees: dict[str, JsonValue] = {"images": True} if model.images else {}
    return {
        "name": name,
        **served,
        "model": called(kind, model),
        "window": window,
        "max_output": reply_share(window, _MOST_OUTPUT),
        "tool_calls": True,
        "cache_hints": 0,
        "count_error_permille": 0,
        # One at a time: each more needs a window's memory of its own.
        "concurrent_requests": 1,
        **sees,
        **thinking_fields(levels_here(kind, model)),
    }


def called(kind: ServerKind, model: FoundModel) -> str:
    """Give what a request calls the model."""
    return file_called(model.name) if kind == "lamplighter" else model.name


def file_called(path: str) -> str:
    """Give what a request calls the model of a file: its name without the folder.

    llama.cpp reads a comma in the name it is given as the start of another.
    """
    return re.sub(r"[^\w.-]+", "-", Path(path).stem)[:_LONGEST_CALLED]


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
