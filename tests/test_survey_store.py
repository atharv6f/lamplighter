"""The survey reads your store without changing it, even its layout."""

import asyncio
import dataclasses
import sqlite3
from pathlib import Path

from lamplighter.adapters.sqlite.database import LAYOUT_VERSION, open_database
from lamplighter.app.config import Config, load_config
from lamplighter.app.main import survey_log
from lamplighter.ports import Failure

SETTINGS = Path(__file__).parents[1] / "lamplighter.toml"


def store_at(folder: Path, layout: int) -> Config:
    made = open_database(folder / "state.db", 0.2)
    assert not isinstance(made, Failure)
    made.execute(f"PRAGMA user_version = {layout}")
    made.close()
    config = load_config(SETTINGS)
    return dataclasses.replace(
        config, store=dataclasses.replace(config.store, dir=str(folder))
    )


def test_a_store_at_an_older_layout_is_refused_and_left_as_it_was(
    tmp_path: Path,
) -> None:
    failure = survey_log(store_at(tmp_path, LAYOUT_VERSION - 1))
    assert isinstance(failure, Failure)
    assert "Start the service or a chat once" in failure.message
    check = sqlite3.connect(tmp_path / "state.db")
    assert check.execute("PRAGMA user_version").fetchone() == (LAYOUT_VERSION - 1,)
    check.close()


def test_a_store_at_this_layout_is_read(tmp_path: Path) -> None:
    opened = survey_log(store_at(tmp_path, LAYOUT_VERSION))
    assert not isinstance(opened, Failure)
    log, close = opened
    try:
        assert asyncio.run(log.sessions(None)) == ()
    finally:
        close()


def test_with_no_store_the_log_is_empty_and_no_store_is_made(tmp_path: Path) -> None:
    config = load_config(SETTINGS)
    config = dataclasses.replace(
        config, store=dataclasses.replace(config.store, dir=str(tmp_path / "none"))
    )
    opened = survey_log(config)
    assert not isinstance(opened, Failure)
    log, close = opened
    close()
    assert asyncio.run(log.sessions(None)) == ()
    assert not (tmp_path / "none").exists()
