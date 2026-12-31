"""How hard each known model can be told to think, by the account it is called at.

The levels come from a list kept in this repo, which `scripts/thinking_levels.py`
writes, so showing them asks nobody. A model that is not on it, and one of an
account whose maker is not known here, is called as its maker set it.
"""

import functools
import json
from collections.abc import Mapping
from importlib import resources
from pathlib import Path
from typing import cast

from lamplighter.ports import EffortRange, FoundModel, JsonValue, ServerKind, from_plain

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
    known = _open_model(model)
    if not said.efforts:
        return known if kind in _READS_ANY_LEVEL else EffortRange()
    usual = known.usual if known.usual in said.efforts else None
    return EffortRange(said.efforts, usual)


def _open_model(model: FoundModel) -> EffortRange:
    # A file is named after its model with more at the end, such as how small it
    # was made, so the longest id that starts one of its names is its own.
    names = [_plain(Path(model.name).name), _plain(model.label)]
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
