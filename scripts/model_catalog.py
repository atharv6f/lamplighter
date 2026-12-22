"""Writes the list of models that Lamplighter offers for each provider's account.

Run it from the repo's root with `uv run python -m scripts.model_catalog FILE`.
FILE is a copy of https://models.dev/api.json, an open list of the models of
each provider with their limits and prices. The result is
`src/lamplighter/app/model_catalog.json`, which the service reads. The list
is under the MIT license, kept beside it in `model_catalog_license.txt`.

A model is left out when no chat could use it, or not as well as its twin:
- it cannot call tools, takes no text or gives anything but text;
- its window is too small for the instructions and the tools;
- its provider has marked it as going away;
- it has no price, since the service could not count what it costs;
- its name is another model's with a date at its end;
- it is for health care, which its provider opens to few accounts;
- its name moves on to a newer model by itself, which the settings refuse;
- it is one of OpenRouter's free ones, whose companies keep what they are
  sent, which this product refuses.
"""

import json
import re
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any, cast

from lamplighter.app.window_share import LEAST_WINDOW, reply_share

CATALOG = Path("src/lamplighter/app/model_catalog.json")
# Each provider's name in both lists, and the page where you make a key.
KEY_PAGES = {
    "anthropic": "https://platform.claude.com/settings/keys",
    "openai": "https://platform.openai.com/api-keys",
    "google": "https://aistudio.google.com/api-keys",
    "openrouter": "https://openrouter.ai/settings/keys",
}
# The page where you add credit.
CREDIT_PAGES = {
    "anthropic": "https://platform.claude.com/settings/billing",
    "openai": "https://platform.openai.com/settings/organization/billing",
    "google": "https://aistudio.google.com/billing",
    "openrouter": "https://openrouter.ai/settings/credits",
}
# The open list has no price for keeping a token an hour. Anthropic's is twice
# the input price:
# https://platform.claude.com/docs/en/build-with-claude/prompt-caching#pricing
_HOUR = {"anthropic": 2}
_DATED = re.compile(r"-(\d{8}|\d{4}-\d\d-\d\d)$")
# The size of prompt this product keeps to. A price for longer prompts
# starts no lower for any model here, but one that did would be the price.
_LONGEST_PROMPT = 100_000

type Table = Mapping[str, Any]


def main() -> int:
    """Write the catalog from the file named, and say how many models it holds."""
    if len(sys.argv) != 2:
        print("usage: python -m scripts.model_catalog FILE", file=sys.stderr)
        return 2
    listed = cast(Table, json.loads(Path(sys.argv[1]).read_text("utf-8")))
    providers = [provider_row(name, listed[name]) for name in KEY_PAGES]
    CATALOG.write_text(catalog_text(providers), "utf-8")
    for row in providers:
        print(f"{row['name']}: {len(row['models'])} models")
    return 0


def provider_row(name: str, provider: Table) -> Table:
    """Give a provider's row, with its newest models first."""
    models = cast(Mapping[str, Table], provider["models"])
    kept = [m for m in models.values() if usable(m) and not twin(m["id"], models)]
    kept.sort(key=lambda model: model["name"])
    kept.sort(key=lambda model: model["release_date"], reverse=True)
    return {
        "name": name,
        "label": provider["name"],
        "key_page": KEY_PAGES[name],
        "credit_page": CREDIT_PAGES[name],
        "models": [model_row(model, _HOUR.get(name)) for model in kept],
    }


def usable(model: Table) -> bool:
    """Say whether a chat could use the model and count what it costs."""
    return (
        takes_a_chat(model)
        and {"input", "output"} <= model.get("cost", {}).keys()
        and 0 < model["limit"]["output"] < model["limit"]["context"]
    )


def takes_a_chat(model: Table) -> bool:
    """Say whether a chat could use the model."""
    kinds = model.get("modalities", {})
    return (
        model.get("tool_call") is True
        and "text" in kinds.get("input", ())
        and kinds.get("output") == ["text"]
        and model.get("status") != "deprecated"
        and model["limit"]["context"] >= LEAST_WINDOW
        and not model["id"].startswith("~")
        and not model["id"].endswith(("-latest", ":free", "-healthcare"))
    )


def sees(model: Table) -> bool:
    """Say whether the model takes images."""
    return "image" in model["modalities"]["input"]


def twin(name: str, models: Mapping[str, Table]) -> bool:
    """Say whether a name is another model's with a date at its end."""
    return _DATED.sub("", name) != name and _DATED.sub("", name) in models


def model_row(model: Table, hour: int | None) -> Table:
    """Give a model's row, with prices in whole micro-dollars for a million tokens.

    `hour` is how many times the input price a token kept for an hour costs.
    """
    cost, window = _cost(model["cost"]), model["limit"]["context"]
    # With no price of its own, a cached token costs what any other does.
    read = cost.get("cache_read", cost["input"])
    write = cost.get("cache_write", cost["input"])
    return {
        "id": model["id"],
        "label": model["name"],
        "window": window,
        "max_output": reply_share(window, model["limit"]["output"]),
        "images": sees(model),
        "prices": {
            "input_uncached": _micro(cost["input"]),
            "cache_read": _micro(read),
            "cache_write": _micro(write),
            "output": _micro(cost["output"]),
            "cache_write_hour": None if hour is None else _micro(cost["input"] * hour),
        },
    }


def _cost(cost: Table) -> Table:
    long = [t for t in cost.get("tiers", ()) if t["tier"]["size"] < _LONGEST_PROMPT]
    return max(long, key=lambda tier: tier["tier"]["size"], default=cost)


def _micro(dollars: float) -> int:
    return round(dollars * 1_000_000)


def catalog_text(providers: list[Table]) -> str:
    """Give the catalog as text, one line for each model, so a change reads well."""
    blocks: list[str] = []
    for row in providers:
        head = json.dumps({k: v for k, v in row.items() if k != "models"})[1:-1]
        models = ",\n  ".join(json.dumps(m, ensure_ascii=False) for m in row["models"])
        blocks.append(f' {{{head}, "models": [\n  {models}\n ]}}')
    return "[\n" + ",\n".join(blocks) + "\n]\n"


if __name__ == "__main__":
    sys.exit(main())
