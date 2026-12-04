"""Keeps every test away from the real own folder that `lamplighter.toml` names.

The settings file names `~/.config/lamplighter`, which on the author's Mac
holds his own instructions and skills. A test that loads that file must not
read them, so the folder is read as a made-up one that does not exist. The
settings still say the real path, as the file does.
"""

import dataclasses
from collections.abc import Mapping
from pathlib import Path

from lamplighter.adapters.builtin_tools import ToolSettings
from lamplighter.app import config
from lamplighter.app.own_context import OwnContext, own_context
from lamplighter.app.run_offers import Offers
from lamplighter.core import (
    ContextSettings,
    MemorySettings,
    RunSettings,
)
from lamplighter.ports import ModelProfile

MADE_UP_OWN = "/made-up/lamplighter-own-folder-for-tests"


def guarded_own_context(
    profiles: Mapping[str, ModelProfile],
    run: RunSettings,
    tools: ToolSettings,
    context: ContextSettings,
    memory: MemorySettings,
    offers: Offers,
) -> OwnContext:
    """Read the own folder as `own_context` does, never the real one at home."""
    real = Path.home() / ".config" / "lamplighter"
    if Path(context.own_dir) == real:
        context = dataclasses.replace(context, own_dir=MADE_UP_OWN)
    return own_context(profiles, run, tools, context, memory, offers)


def guard() -> None:
    """Make the settings loader of this process use the guarded reader."""
    config.own_context = guarded_own_context  # pyright: ignore[reportAttributeAccessIssue]
