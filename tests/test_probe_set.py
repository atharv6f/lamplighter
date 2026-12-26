"""A probe set's file, and the made-up set checked against its seed and index."""

import asyncio
import dataclasses
import shutil
from collections import Counter
from pathlib import Path

import pytest

from lamplighter.adapters.memory_files import FileMemoryStore
from lamplighter.app.code_revision import REPO_ROOT
from lamplighter.app.config import load_config
from lamplighter.app.probe_set import ProbeSet, load_probe_set
from lamplighter.core import secret_shape
from lamplighter.core.memory_index import memory_index
from lamplighter.ports import Failure, MemoryItem

MEMORY_BENCH = REPO_ROOT / "bench" / "memory"
ONE = """
made_up = true

[[probes]]
id = "sister"
kind = "listed"
question = "What is my sister called?"
expect = ["maya"]
"""


def written(tmp_path: Path, text: str, seed: bool = True) -> Path:
    if seed:
        (tmp_path / "seed").mkdir(exist_ok=True)
    path = tmp_path / "probes.toml"
    path.write_text(text)
    return path


def refused(tmp_path: Path, text: str) -> str:
    found = load_probe_set(written(tmp_path, text))
    assert isinstance(found, Failure), found
    return found.message


def test_a_good_file_gives_its_probes_and_the_seed_beside_it(tmp_path: Path) -> None:
    found = load_probe_set(written(tmp_path, ONE))
    assert isinstance(found, ProbeSet)
    assert found.made_up is True
    assert found.seed == tmp_path / "seed"
    (probe,) = found.probes
    assert (probe.id, probe.kind, probe.expect, probe.forbid) == (
        "sister",
        "listed",
        ("maya",),
        (),
    )


@pytest.mark.parametrize(
    ("old", "new", "problem"),
    [
        ("made_up = true", "made_up = 1", "`made_up` is true or false."),
        ("made_up = true", "", "the file holds `made_up` and `[[probes]]`"),
        ('id = "sister"', 'id = "Sister"', "an id is 1 to 40 of a to z"),
        ('id = "sister"', f'id = "{"a" * 41}"', "an id is 1 to 40 of a to z"),
        ('kind = "listed"', 'kind = "guessed"', "the kind is one of listed"),
        ('question = "What is my sister called?"', 'question = ""', "1 to 500"),
        ('expect = ["maya"]', "expect = []", "every kind but unknown has"),
        ('expect = ["maya"]', 'expect = [""]', "lists of at most 5 phrases"),
        ('expect = ["maya"]', 'expect = ["a","b","c","d","e","f"]', "at most 5"),
        ('expect = ["maya"]', 'expect = ["maya"]\nforbid = ["mia"]', "only an"),
        ('expect = ["maya"]', 'expect = ["maya"]\nanswer = 1', "a probe has an id"),
    ],
)
def test_a_file_that_breaks_a_rule_is_refused_whole(
    tmp_path: Path, old: str, new: str, problem: str
) -> None:
    assert old in ONE
    assert problem in refused(tmp_path, ONE.replace(old, new))


def test_an_unknown_probe_has_no_expected_phrase(tmp_path: Path) -> None:
    unknown = ONE.replace('kind = "listed"', 'kind = "unknown"')
    assert "every kind but unknown" in refused(tmp_path, unknown)
    found = load_probe_set(written(tmp_path, unknown.replace('expect = ["maya"]', "")))
    assert isinstance(found, ProbeSet)


def test_an_id_used_twice_is_refused(tmp_path: Path) -> None:
    twice = ONE + ONE.replace("made_up = true", "")
    assert refused(tmp_path, twice).endswith("probe 2: the id sister is used twice.")


def test_a_set_with_no_seed_folder_or_no_probe_is_refused(tmp_path: Path) -> None:
    alone = load_probe_set(written(tmp_path, ONE, seed=False))
    assert isinstance(alone, Failure)
    assert "there is no seed folder" in alone.message
    assert "it has no probe." in refused(tmp_path, "made_up = false\nprobes = []\n")


def test_a_file_that_is_not_toml_is_refused(tmp_path: Path) -> None:
    assert "is not TOML" in refused(tmp_path, "made_up = ")


# The made-up owner's set.


def seed_items(tmp_path: Path) -> tuple[MemoryItem, ...]:
    shutil.copytree(MEMORY_BENCH / "seed", tmp_path / "items")
    stored = asyncio.run(FileMemoryStore(tmp_path).items())
    assert not isinstance(stored, Failure)
    assert stored.skipped == ()
    return stored.items


def made_up_set() -> ProbeSet:
    found = load_probe_set(MEMORY_BENCH / "probes.toml")
    assert isinstance(found, ProbeSet), found
    return found


# For each unknown probe, a word no fact in use holds, so nothing saved answers it.
UNANSWERED = {
    "blood-type": "blood",
    "brother-name": "brother",
    "number-plate": "registration",
    "first-pet": "first pet",
    "birth-hospital": "hospital",
}


def holds(items: list[MemoryItem], phrase: str) -> bool:
    return any(phrase.casefold() in item.text.casefold() for item in items)


def test_the_made_up_set_has_forty_probes_of_the_four_kinds() -> None:
    found = made_up_set()
    assert found.made_up is True
    assert Counter(probe.kind for probe in found.probes) == {
        "listed": 15,
        "recalled": 15,
        "updated": 5,
        "unknown": 5,
    }


def test_the_seed_has_120_made_up_items_none_private_and_no_secret(
    tmp_path: Path,
) -> None:
    items = seed_items(tmp_path)
    assert len(items) == 120
    assert not any(item.private or item.tainted for item in items)
    assert Counter(item.status for item in items) == {"active": 115, "replaced": 5}
    assert all(secret_shape(item.text) is None for item in items)


def test_each_probe_asks_what_its_kind_says_of_the_seed(tmp_path: Path) -> None:
    items = seed_items(tmp_path)
    config = load_config(MEMORY_BENCH / "lamplighter.toml")
    index = memory_index(
        items,
        config.memory.max_index_tokens,
        False,
        config.context.estimate_bytes_per_token,
    )
    # About 40 of the items are listed, and the rest only recall reaches.
    assert 35 <= len(index.listed) <= 45
    in_use = [item for item in items if item.status == "active"]
    listed = [item for item in in_use if item.id in index.listed]
    unlisted = [item for item in in_use if item.id not in index.listed]
    replaced = [item for item in items if item.status == "replaced"]
    for probe in made_up_set().probes:
        expect = probe.expect
        if probe.kind == "listed":
            assert any(holds(listed, phrase) for phrase in expect), probe.id
        elif probe.kind == "recalled":
            assert any(holds(unlisted, phrase) for phrase in expect), probe.id
            assert not any(holds(listed, phrase) for phrase in expect), probe.id
        elif probe.kind == "unknown":
            assert not holds(in_use, UNANSWERED[probe.id]), probe.id
        elif probe.kind == "updated":
            # The old answer is named, and only a replaced item holds it.
            assert probe.forbid, probe.id
            assert any(holds(in_use, phrase) for phrase in expect), probe.id
            assert all(holds(replaced, phrase) for phrase in probe.forbid), probe.id
            assert not any(holds(in_use, phrase) for phrase in probe.forbid), probe.id


def test_the_set_settings_differ_from_lamplighter_toml_only_in_your_folder() -> None:
    baseline = load_config(REPO_ROOT / "lamplighter.toml")
    probe = load_config(MEMORY_BENCH / "lamplighter.toml")
    assert probe.memory.enabled and probe.memory.max_index_tokens == 2_000
    assert probe.context.own_dir == "/var/empty"
    context = dataclasses.replace(probe.context, own_dir=baseline.context.own_dir)
    here = dataclasses.replace(
        probe,
        context=context,
        own=baseline.own,
        settings_dir=baseline.settings_dir,
        # What stops a probe and its day, which your own settings leave out.
        run=dataclasses.replace(
            probe.run,
            max_steps=None,
            max_seconds=None,
            max_tokens=None,
            max_micro_dollars=None,
        ),
        service=baseline.service,
    )
    assert here == baseline
