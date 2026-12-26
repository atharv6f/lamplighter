"""A measurement's own store gets its settings in use before the service starts."""

import asyncio
from pathlib import Path
from types import SimpleNamespace

import pytest

from lamplighter.app.config_record import read_draft
from lamplighter.app.main import rollout_ledger
from lamplighter.ports import Failure, OverrideRow, config_record_id, rollout_state
from scripts.measure import own_config, own_service
from scripts.measure.own_config import REASON, put_in_use
from scripts.measure.own_settings import Own, own_settings


def _rows(own: Own) -> list[OverrideRow]:
    rows = asyncio.run(rollout_ledger(str(own.store)).rows())
    assert not isinstance(rows, Failure)
    return [row for row in rows if isinstance(row, OverrideRow)]


def _draft_id(own: Own) -> str:
    draft = read_draft(own.settings)
    assert not isinstance(draft, str)
    return config_record_id(draft.record)


def test_a_new_store_gets_the_settings_in_use_once(tmp_path: Path) -> None:
    own = own_settings(tmp_path)
    put_in_use(own)
    put_in_use(own)
    rows = asyncio.run(rollout_ledger(str(own.store)).rows())
    assert not isinstance(rows, Failure)
    assert rollout_state(rows).active == _draft_id(own)
    (row,) = _rows(own)
    assert row.body.reason == REASON and row.body.previous is None


def test_a_refused_draft_stops_the_measurement(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    own = own_settings(tmp_path)

    def no(question: str) -> str:
        del question
        return "no"

    monkeypatch.setattr(own_config, "_your_measurement_yes", no)
    with pytest.raises(SystemExit, match="could not be put in use"):
        put_in_use(own)
    assert _rows(own) == []


def test_the_service_starts_on_a_store_with_the_settings_in_use(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    own = own_settings(tmp_path)
    active: list[str | None] = []

    def popen(line: list[str], cwd: Path) -> None:
        del line, cwd
        rows = asyncio.run(rollout_ledger(str(own.store)).rows())
        assert not isinstance(rows, Failure)
        active.append(rollout_state(rows).active)

    # Only the service's own start is faked: reading the code's revision
    # runs git through the real subprocess module.
    monkeypatch.setattr(own_service, "subprocess", SimpleNamespace(Popen=popen))
    own_service.start_service(own)
    assert active == [_draft_id(own)]


def test_a_store_with_another_config_in_use_stops_the_measurement(
    tmp_path: Path,
) -> None:
    own = own_settings(tmp_path)
    put_in_use(own)
    text = own.settings.read_text()
    own.settings.write_text(text.replace("model_retries = 2", "model_retries = 1", 1))
    with pytest.raises(SystemExit, match="has config .* in use"):
        put_in_use(own)
    assert len(_rows(own)) == 1
