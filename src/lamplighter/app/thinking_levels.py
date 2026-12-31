"""How hard each known model can be told to think, by the account it is called at.

The levels come from a list kept in this repo, which `scripts/thinking_levels.py`
writes, so showing them asks nobody. A model that is not on it, and one of an
account whose maker is not known here, is called as its maker set it.
"""

import dataclasses
import functools
import json
from collections.abc import Mapping, Sequence
from importlib import resources
from pathlib import Path
from typing import cast

from lamplighter.app.model_settings import ModelEntry
from lamplighter.ports import (
    EffortRange,
    FoundModel,
    JsonValue,
    ModelProfile,
    ServerKind,
    from_plain,
)

_FILE = "thinking_levels.json"
# Whose models each account offers, as the list writes the makers.
_MAKER_OF: Mapping[str, str] = {
    "anthropic": "anthropic",
    "openai": "openai",
    "chatgpt": "openai",
    "google": "google",
    "deepseek": "deepseek",
    "xai": "x-ai",
    "moonshotai": "moonshotai",
    "moonshotai_cn": "moonshotai",
    "zai": "z-ai",
}
# Accounts where "none" is one more level. Anthropic has another field for it,
# which most of its models refuse. The rest take chat completions, where
# DeepSeek has another field too and Google's newest models refuse it.
_TAKES_NONE = frozenset({"openrouter", "openai", "chatgpt"})
# Anthropic's own default is `high` but for these, and the list has another for
# some, which is OpenRouter's:
# https://platform.claude.com/docs/en/build-with-claude/effort
_USUALLY_MEDIUM = frozenset(
    {"claude-opus-5-6", "claude-opus-5-5", "claude-sonnet-5-6", "claude-haiku-5-5"}
)

# What runs these passes over a level that the model has no use for. Ollama and
# LM Studio say nothing of a model that cannot think, and Ollama refuses to have
# one asked to.
_READS_ANY_LEVEL: frozenset[ServerKind] = frozenset({"llama_cpp", "lamplighter"})


def hosted_levels(account: str, model_id: str) -> EffortRange:
    """Give how hard a model can be told to think when it is called at `account`."""
    plain = model_id.partition(":")[0]
    if account == "openrouter":
        return _listed().get(plain, EffortRange())
    maker = _MAKER_OF.get(account)
    if maker is None:
        return EffortRange()
    found = _by_plain_id().get(_plain(f"{maker}/{plain}"), EffortRange())
    if account == "anthropic" and found.efforts:
        usual = "medium" if plain in _USUALLY_MEDIUM else "high"
        found = EffortRange(found.efforts, usual)
    return found if account in _TAKES_NONE else _without_none(found)


def levels_here(kind: ServerKind, model: FoundModel) -> EffortRange:
    """Give how hard a model on this Mac can be told to think.

    What its app says comes first. Where llama.cpp runs a model file and says
    nothing, it goes by the name of the open model the file was made from.
    """
    said = model.thinking
    if said.usual is not None:
        return said
    known = _open_model([model.name, model.label])
    if not said.efforts:
        return known if kind in _READS_ANY_LEVEL else EffortRange()
    usual = known.usual if known.usual in said.efforts else None
    return EffortRange(said.efforts, usual)


def entry_levels(entry: ModelEntry) -> EffortRange:
    """Give how hard an entry's model can be told to think.

    An entry written by hand, or before models had levels, says none, and then
    the list does. The entry stays as it was written, so its config keeps its id
    and there is nothing for you to put in use.
    """
    profile = entry.profile
    if profile.efforts:
        return EffortRange(profile.efforts, profile.usual_effort)
    if not profile.stays_on_mac:
        return hosted_levels(profile.adapter, profile.model)
    return _open_model(_called_here(entry))


def with_levels(entry: ModelEntry) -> ModelEntry:
    """Give the entry for a run, with the levels that `entry_levels` gives."""
    profile = with_efforts(entry.profile, entry_levels(entry))
    return dataclasses.replace(entry, profile=profile)


def with_efforts(profile: ModelProfile, levels: EffortRange) -> ModelProfile:
    """Give the model as one that can be told to think so hard."""
    return dataclasses.replace(
        profile, efforts=levels.efforts, usual_effort=levels.usual
    )


def _called_here(entry: ModelEntry) -> Sequence[str]:
    # What may hold the name of the open model that an entry on this Mac was
    # made from. None for an app that would have to say itself whether its
    # model can think.
    names = [entry.profile.model, entry.label or ""]
    if entry.yours is not None:
        reads_any = entry.yours.kind in _READS_ANY_LEVEL
        return [entry.yours.file, *names] if reads_any else []
    if entry.local is None or entry.local.kind != "llama.cpp":
        return []
    # Its server calls it by any name, so its weights say which it is.
    weights = entry.local.weights
    return names if weights is None else [weights.repo, weights.folder, *names]


def _open_model(called: Sequence[str]) -> EffortRange:
    # A file is named after its model with more at the end, such as how small it
    # was made, so the longest id that starts one of its names is its own.
    names = [_plain(Path(name).name) for name in called]
    ids = {_plain(name.rpartition("/")[2]): name for name in _listed()}
    fits = [i for i in ids if any(f"{name}-".startswith(f"{i}-") for name in names)]
    return _listed()[ids[max(fits, key=len)]] if fits else EffortRange()


def _without_none(levels: EffortRange) -> EffortRange:
    efforts = levels.efforts[1:] if "none" in levels.efforts else levels.efforts
    if len(efforts) < 2:
        return EffortRange()
    return EffortRange(efforts, levels.usual if levels.usual in efforts else None)


def _plain(name: str) -> str:
    # Makers write `4-5` where the list has `4.5`, and a label has spaces.
    return name.lower().replace(".", "-").replace(" ", "-").replace(":", "-")


@functools.cache
def _by_plain_id() -> Mapping[str, EffortRange]:
    return {_plain(name): levels for name, levels in _listed().items()}


@functools.cache
def _listed() -> Mapping[str, EffortRange]:
    # It is part of the code, so one that is wrong is a bug.
    text = resources.files("lamplighter.app").joinpath(_FILE).read_text("utf-8")
    rows = cast(dict[str, list[JsonValue]], json.loads(text))
    return {
        name: from_plain(EffortRange, {"efforts": efforts, "usual": usual})
        for name, (efforts, usual) in rows.items()
    }
