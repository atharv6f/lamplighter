"""The checks a screen server's start script makes before the server runs."""

import json
from pathlib import Path
from typing import cast

from lamplighter.app.weights_hash import weights_hash
from lamplighter.core import MOST_CONCURRENCY
from lamplighter.ports import Failure, is_hash

_SOURCE = "screen check-server"
LEAST_PORT = 1024
MOST_PORT = 65535


def check_server(
    home: Path, port: str, weights: str, adapter: str, concurrency: str
) -> Failure | None:
    """Give why a screen server may not start with these words, or None.

    The port is a whole number from 1,024 to 65,535 and the concurrency one
    from 1 to 8. The base's folder must hash to the name it is under, and
    so must the adapter's, unless the adapter is `none`. The adapter must
    have been trained on this base, as its manifest says, and not be
    stale: one the sweep marked, as trained on a session since deleted or
    made private, is never served.
    """
    if not _whole_in(port, LEAST_PORT, MOST_PORT):
        return _refused(f"The port {port!r} is not a whole number from 1024 to 65535.")
    if not _whole_in(concurrency, 1, MOST_CONCURRENCY):
        return _refused(
            f"The concurrency {concurrency!r} is not from 1 to {MOST_CONCURRENCY}."
        )
    base = _hashed_as(home / "bases" / weights, weights, "base")
    if base is not None or adapter == "none":
        return base
    folder = home / "adapters" / adapter
    hashed = _hashed_as(folder / "adapter", adapter, "adapter")
    if hashed is not None:
        return hashed
    manifest = _manifest(folder / "manifest.json")
    if manifest.get("base") != weights:
        return _refused(f"The adapter {adapter} was not trained on the base {weights}.")
    if manifest.get("stale") is True:
        why = manifest.get("stale_why")
        return _refused(f"The adapter {adapter} is stale: {why}")
    return None


def _whole_in(text: str, least: int, most: int) -> bool:
    return text.isdigit() and text.isascii() and least <= int(text) <= most


def _hashed_as(folder: Path, name: str, what: str) -> Failure | None:
    if not is_hash(name):
        return _refused(f"The {what} {name!r} is not a SHA-256.")
    found = weights_hash(folder)
    if isinstance(found, Failure):
        return found
    if found != name:
        return _refused(f"The {what} folder {folder} hashes to {found}, not its name.")
    return None


def _manifest(path: Path) -> dict[str, object]:
    # The manifest is outside the hashed folder, so it is read as data that
    # may be missing or damaged, and then names no base.
    try:
        plain: object = json.loads(path.read_text())
    except (OSError, ValueError):
        return {}
    return cast(dict[str, object], plain) if isinstance(plain, dict) else {}


def _refused(message: str) -> Failure:
    return Failure(kind="invalid_input", effect="none", message=message, source=_SOURCE)
