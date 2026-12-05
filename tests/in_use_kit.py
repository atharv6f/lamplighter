"""A stand-in for the trial's check that a settings file's config is in use."""

from collections.abc import Callable
from pathlib import Path


def in_use_of(settings: Path) -> Callable[[Path, Path], str | None]:
    """Give a check that passes for `settings` alone, as when its config is in use."""

    def in_use_wrong(_store: Path, asked: Path) -> str | None:
        return None if asked == settings else f"Made up: {asked.name} is not in use."

    return in_use_wrong
