"""The threat model page names every way text gets in and every protected path."""

import os
import re
from pathlib import Path

from lamplighter.app.config import load_config
from lamplighter.app.main import tool_entries

ROOT = Path(__file__).parents[1]
PAGE = ROOT / "docs" / "threat_model.md"
SETTINGS = ROOT / "lamplighter.toml"


def section(title: str) -> str:
    text = PAGE.read_text()
    start = text.index(f"## {title}\n")
    end = text.find("\n## ", start + 1)
    return text[start : end if end != -1 else len(text)]


def test_the_ways_in_name_every_tool_that_taints() -> None:
    table = section("Where outside text gets in")
    named = set(re.findall(r"`([a-z_]+)`", table))
    tainting = {
        entry.spec.name for entry in tool_entries(load_config(SETTINGS)) if entry.taints
    }
    assert tainting, "no built-in tool taints"
    assert tainting <= named, tainting - named


def test_the_protected_paths_are_the_seven_the_code_gives() -> None:
    config = load_config(SETTINGS)
    assert config.protected == (
        str(SETTINGS.parent.resolve()),
        str(ROOT.resolve()),
        config.store.dir,
        os.path.expanduser("~/Library/Application Support/Lamplighter"),
        os.path.expanduser("~/lamplighter-models/screen"),
        config.context.own_dir,
        config.bench_dir,
    )
    words = section("Words")
    line = next(part for part in words.split("\n- ") if "**A protected path**" in part)
    names = ("the settings file's folder", "the code's checkout", "the store")
    for name in (
        *names,
        "the folder of the app's versions",
        "the screen's folder",
        "your own folder",
        "the bench's folder",
    ):
        assert name in line, name


def test_the_page_holds_no_planning_word() -> None:
    assert not re.search(r"\blayer\s*\d", PAGE.read_text(), re.IGNORECASE)
