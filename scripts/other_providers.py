"""Writes the list of providers you can find by name and add an account at.

Run it from the repo's root with `uv run python -m scripts.other_providers FILE`.
FILE is a copy of https://models.dev/api.json, as for `scripts/model_catalog.py`,
whose license covers this list too. The result is
`src/lamplighter/app/other_providers.json`. It holds every provider that
takes chat completions at one fixed address, and the models a chat could use.

A provider is left out when an account there would not work here:
- its address is not the same for everyone, is on your own Mac, or is not
  encrypted;
- it takes another format only;
- none of its models could be used.
The four providers with a place of their own are in `model_catalog.json`.
"""

import json
import re
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import cast

from lamplighter.app.window_share import reply_share
from scripts.model_catalog import KEY_PAGES, Table, model_row, sees, takes_a_chat, twin

LIST = Path("src/lamplighter/app/other_providers.json")
_CHAT = "@ai-sdk/openai-compatible"
# The open list has no address for a provider with a library of its own. Each
# one here is from that library's code or the provider's documentation.
_ADDRESSES = {
    "aihubmix": "https://aihubmix.com/v1",
    "cerebras": "https://api.cerebras.ai/v1",
    "cohere": "https://api.cohere.ai/compatibility/v1",
    "deepinfra": "https://api.deepinfra.com/v1/openai",
    "groq": "https://api.groq.com/openai/v1",
    "minimax": "https://api.minimax.io/v1",
    "mistral": "https://api.mistral.ai/v1",
    "togetherai": "https://api.together.xyz/v1",
    "venice": "https://api.venice.ai/api/v1",
    "vercel": "https://ai-gateway.vercel.sh/v1",
    "xai": "https://api.x.ai/v1",
}
_PRICES = ("input_uncached", "cache_read", "cache_write", "output")


def main() -> int:
    """Write the list from the file named, and say how much it holds."""
    if len(sys.argv) != 2:
        print("usage: python -m scripts.other_providers FILE", file=sys.stderr)
        return 2
    listed = cast(Mapping[str, Table], json.loads(Path(sys.argv[1]).read_text("utf-8")))
    rows = provider_rows(listed)
    LIST.write_text(list_text(rows), "utf-8")
    print(f"{len(rows)} providers, {sum(len(row['models']) for row in rows)} models")
    return 0


def provider_rows(listed: Mapping[str, Table]) -> list[Table]:
    """Give a row for each provider an account can be added at, by its label."""
    rows: list[Table] = []
    for name, provider in listed.items():
        address = _address(name, provider)
        if name in KEY_PAGES or address is None:
            continue
        models = _models(cast(Mapping[str, Table], provider["models"]))
        if models:
            row = {"name": key_name(name), "label": provider["name"]}
            page = {"address": address, "page": provider["doc"]}
            rows.append({**row, **page, "models": models})
    rows.sort(key=lambda row: (row["label"].casefold(), row["name"]))
    return rows


def key_name(name: str) -> str:
    """Give the provider's name in the settings and in the Keychain.

    A name there has only small letters, digits and `_`, a letter first.
    """
    plain = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
    return plain if plain[0].isalpha() else f"p{plain}"


def _address(name: str, provider: Table) -> str | None:
    address = _ADDRESSES.get(name)
    if address is None and provider["npm"] == _CHAT:
        address = provider["api"].rstrip("/")
    if address is None or "$" in address or not address.startswith("https://"):
        return None
    return address


def _models(models: Mapping[str, Table]) -> list[list[object]]:
    kept = [m for m in models.values() if takes_a_chat(m) and not twin(m["id"], models)]
    kept.sort(key=lambda model: model["name"])
    kept.sort(key=lambda model: model["release_date"], reverse=True)
    return [_model(model) for model in kept]


def _model(model: Table) -> list[object]:
    """Give a model as a short list, since there are thousands.

    It has the id, the name to show, the window, the most output, whether it
    takes images, and the four prices where the list has any.
    """
    window, most = model["limit"]["context"], model["limit"]["output"]
    # Some give the window itself as the most output. A prompt needs room too.
    most = reply_share(window, most if 0 < most < window else window // 2)
    row: list[object] = [model["id"], model["name"], window, most, sees(model)]
    if {"input", "output"} <= model.get("cost", {}).keys():
        prices = model_row(model, None)["prices"]
        row += [prices[kind] for kind in _PRICES]
    return row


def list_text(rows: list[Table]) -> str:
    """Give the list as text, one line for each provider."""
    lines = [json.dumps(row, ensure_ascii=False, separators=(",", ":")) for row in rows]
    return "[\n" + ",\n".join(lines) + "\n]\n"


if __name__ == "__main__":
    sys.exit(main())
