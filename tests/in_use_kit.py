"""A stand-in for the trial's check that a settings file's config is in use."""

from collections.abc import Callable
from pathlib import Path

from scripts.trial.config_in_use import NotInUse


def in_use_of(settings: Path) -> Callable[[Path, Path], NotInUse | None]:
    """Give a check that passes for `settings` alone, as when its config is in use."""

    def in_use_wrong(_store: Path, asked: Path) -> NotInUse | None:
        if asked == settings:
            return None
        return NotInUse(f"Made up: {asked.name} is not in use.", "made-up fix")

    return in_use_wrong
