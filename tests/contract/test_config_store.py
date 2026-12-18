"""The promises of the config store, checked on every adapter of it."""

import asyncio
from collections.abc import Callable, Coroutine
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from lamplighter.adapters import CountingIds, FileConfigStore
from lamplighter.adapters.in_memory import InMemoryConfigStore
from lamplighter.app.config_record import refused_config
from lamplighter.ports import (
    ConfigStore,
    Failure,
    JsonObject,
    canonical_json,
    config_record_id,
)
from tests.config_kit import changed, made_up_record, stored_ids, with_skill
from tests.contract.owner_part import parts_for

STORES: dict[str, Callable[[Path], ConfigStore]] = parts_for(
    "ConfigStore",
    {
        "in_memory": lambda _: InMemoryConfigStore(refused_config),
        "file": lambda folder: FileConfigStore(
            folder / "loop" / "configs", refused_config, CountingIds("tmp")
        ),
    },
)


def run[T](call: Coroutine[Any, Any, T]) -> T:
    return asyncio.run(call)


@pytest.fixture(params=list(STORES.values()), ids=list(STORES))
def store(request: pytest.FixtureRequest, tmp_path: Path) -> ConfigStore:
    return request.param(tmp_path)


def stored(store: ConfigStore, record: JsonObject) -> str:
    found = run(store.put(record))
    assert isinstance(found, str), found
    return found


def test_put_gives_the_records_id_and_get_gives_the_record_back(
    store: ConfigStore, tmp_path: Path
) -> None:
    record = with_skill(made_up_record(tmp_path))
    config_id = stored(store, record)
    assert config_id == config_record_id(record)
    got = run(store.get(config_id))
    assert not isinstance(got, Failure), got
    assert canonical_json(got) == canonical_json(record)


def test_a_second_put_of_the_same_record_gives_the_same_id(
    store: ConfigStore, tmp_path: Path
) -> None:
    record = made_up_record(tmp_path)
    first = stored(store, record)
    assert stored(store, record) == first
    assert stored_ids(store) == [first]


def test_a_record_the_check_refuses_is_not_stored(
    store: ConfigStore, tmp_path: Path
) -> None:
    record = changed(made_up_record(tmp_path), "v", to=2)
    refused = run(store.put(record))
    assert isinstance(refused, Failure)
    assert refused.kind == "invalid_input"
    assert run(store.ids()) == ()


def test_an_id_never_stored_is_not_found(store: ConfigStore, tmp_path: Path) -> None:
    stored(store, made_up_record(tmp_path))
    for asked in ("a" * 64, "not an id", "../" + "a" * 61):
        found = run(store.get(asked))
        assert isinstance(found, Failure)
        assert found.kind == "invalid_input"
        assert "No config of the id" in found.message


def test_ids_gives_every_stored_id(store: ConfigStore, tmp_path: Path) -> None:
    assert run(store.ids()) == ()
    record = made_up_record(tmp_path)
    other = with_skill(record)
    expected = {stored(store, record), stored(store, other)}
    assert set(stored_ids(store)) == expected


def test_removing_cut_writes_never_removes_a_stored_config(
    store: ConfigStore, tmp_path: Path
) -> None:
    record = made_up_record(tmp_path)
    config_id = stored(store, record)
    assert run(store.remove_cut_writes(datetime.now(UTC) + timedelta(days=1))) == 0
    assert list(stored_ids(store)) == [config_id]
    assert not isinstance(run(store.get(config_id)), Failure)


def test_puts_at_once_in_one_process_each_get_the_right_id(
    store: ConfigStore, tmp_path: Path
) -> None:
    base = made_up_record(tmp_path)
    records = [
        changed(base, "instructions", to=f"Made-up instruction {number % 7}.\n")
        for number in range(20)
    ]

    async def all_at_once() -> list[str | Failure]:
        return await asyncio.gather(*(store.put(record) for record in records))

    answers = run(all_at_once())
    assert answers == [config_record_id(record) for record in records]
    assert len(set(stored_ids(store))) == 7
