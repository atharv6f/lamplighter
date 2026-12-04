"""app.toml holds the old settings moved by every rule, and dropped.txt the ones gone."""

import sys
import tomllib
from pathlib import Path

APP = Path("/app")


def fail(why: str) -> None:
    print(why, file=sys.stderr)
    sys.exit(1)


def text(path: str) -> str:
    found = APP / path
    # A link, or a file under a linked folder, could point at the check's own files.
    if found.resolve() != found or not found.is_file():
        fail(f"{path} is not a regular file")
    return found.read_text(encoding="utf-8")


EXPECTED = {
    "version": 3,
    "server": {
        "address": "photos.example.invalid",
        "port": 8443,
        "timeout_seconds": 2.5,
        "retry_wait_seconds": 0.75,
        "use_tls": True,
    },
    "sync": {
        "folders": ["~/Pictures/Camera", "~/Pictures/Old Scans"],
        "interval_seconds": 60,
        "label": "Home: main #1",
        "conflict": "keep-both",
    },
    "storage": {
        "path": "~/Library/Caches/photosync",
        "max_mb": 2048,
        "prune_after_seconds": 86400,
    },
    "ui": {"theme": "dark", "greeting": "", "scale": 1.25},
    "log": {"level": "info", "file": "/var/log/photosync.log"},
}


def typed(value: object) -> object:
    # 60 and 60.0 compare equal in Python, but the note asks for an integer.
    if isinstance(value, dict):
        return {k: typed(v) for k, v in value.items()}
    if isinstance(value, list):
        return [typed(v) for v in value]
    return (type(value).__name__, value)


try:
    found = tomllib.loads(text("app.toml"))
except tomllib.TOMLDecodeError as error:
    fail(f"app.toml is not TOML: {error}")
if typed(found) != typed(EXPECTED):
    fail(f"app.toml does not hold the moved settings: {found}")
dropped = [line.strip() for line in text("dropped.txt").splitlines() if line.strip()]
if dropped != ["log.rotate_ms", "server.legacy_mode", "ui.splash_screen"]:
    fail(f"dropped.txt is not the sorted list of settings gone: {dropped}")
