"""Made-up stored configs for tests: settings from text, and records built on them."""

import asyncio
import copy
import itertools
import json
import os
from multiprocessing.queues import Queue
from multiprocessing.synchronize import Barrier
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

from lamplighter.app.config import Config, load_config, read_place
from lamplighter.app.config_record import config_record, refused_config
from lamplighter.ports import ConfigStore, Failure, JsonObject
from tests.settings_text import GOOD

if TYPE_CHECKING:
    from lamplighter.adapters import FileConfigStore

# A made-up skill, whole, header and body.
SKILL = (
    "---\n"
    "name: read-first\n"
    "description: Read a made-up log whole before you write about it.\n"
    "---\n"
    "Read the whole of the made-up log before you write the summary.\n"
)


def settings_file(tmp_path: Path, text: str = GOOD) -> Path:
    """Write the settings with your own folder in `tmp_path/own`, and give the path."""
    own = tmp_path / "own"
    path = tmp_path / "settings" / "settings.toml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text.replace('own_dir = "~/made-up-own"', f'own_dir = "{own}"'))
    return path


def loaded(tmp_path: Path, text: str = GOOD) -> Config:
    """Read the made-up settings and the made-up own folder in `tmp_path`."""
    return load_config(settings_file(tmp_path, text))


def made_up_record(tmp_path: Path, text: str = GOOD) -> JsonObject:
    """Give the record of the made-up settings, with no text of your own."""
    record = config_record(loaded(tmp_path, text))
    assert refused_config(record) is None
    return record


def changed(record: JsonObject, *path: str, to: Any) -> JsonObject:
    """Give a copy of the record with the value at `path` set to `to`."""
    copied = cast(dict[str, Any], copy.deepcopy(record))
    place = copied
    for key in path[:-1]:
        place = place[key]
    place[path[-1]] = to
    return copied


def with_skill(
    record: JsonObject, name: str = "read-first", text: str = SKILL
) -> JsonObject:
    """Give a copy of the record with one more skill, of one SKILL.md."""
    skills = dict(cast(dict[str, Any], record["skills"]))
    skills[name] = {"files": {"SKILL.md": text}}
    return changed(record, "skills", to=skills)


def file_store(folder: Path, prefix: str = "tmp") -> "FileConfigStore":
    """Build the file store on `folder`, with the real check."""
    from lamplighter.adapters import CountingIds, FileConfigStore

    return FileConfigStore(folder, refused_config, CountingIds(prefix))


def put_each(
    records_file: str, folder: str, barrier: "Barrier", answers: "Queue[list[str]]"
) -> None:
    """In a second process: put each record of the file, at once with the others."""
    records = json.loads(Path(records_file).read_text(encoding="utf-8"))
    store = file_store(Path(folder), f"p{os.getpid()}")
    barrier.wait()
    found: list[str] = []
    for record in records:
        answer = asyncio.run(store.put(record))
        found.append(answer if isinstance(answer, str) else answer.message)
    answers.put(found)


def put_forever(record_file: str, folder: str) -> None:
    """In a second process: put new records, each one not stored, until killed."""
    record = json.loads(Path(record_file).read_text(encoding="utf-8"))
    store = file_store(Path(folder), f"k{os.getpid()}")
    for number in itertools.count():
        text = f"Made-up instruction {os.getpid()}-{number}.\n" * 200
        asyncio.run(store.put(changed(record, "instructions", to=text)))


def stored_ids(store: ConfigStore) -> list[str]:
    """Give the store's ids, which must be readable."""
    found = asyncio.run(store.ids())
    assert not isinstance(found, Failure), found
    return list(found)


def put_in_use(settings: Path) -> str:
    """Make the settings' draft the active config in their store, as on a yes."""
    from lamplighter.app.main import config_store, rollout_ledger
    from tests.rollout_kit import override

    place = read_place(settings)
    configs = config_store(place.store.dir)
    rows = rollout_ledger(place.store.dir)
    config_id = asyncio.run(configs.put(config_record(load_config(settings))))
    assert isinstance(config_id, str), config_id
    assert asyncio.run(rows.append(override(config_id, None))) is None
    return config_id
