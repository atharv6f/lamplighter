"""The `[memory]` table: its ranges, and its budget counted in the front."""

import re
from pathlib import Path

import pytest

from lamplighter.app.config import load_config
from lamplighter.core import MemorySettings
from tests.settings_text import GOOD
from tests.test_own_files import write_skill

REPO = Path(__file__).resolve().parents[1]
OFF = "[memory]\nenabled = false\n"
ON = "[memory]\nenabled = true\n"


def written(tmp_path: Path, *changes: tuple[str, str]) -> Path:
    text = GOOD.replace('own_dir = "~/made-up-own"', f'own_dir = "{tmp_path / "own"}"')
    for old, new in changes:
        assert old in text
        text = text.replace(old, new)
    path = tmp_path / "settings.toml"
    path.write_text(text)
    return path


def test_the_table_is_read_into_its_record(tmp_path: Path) -> None:
    config = load_config(written(tmp_path, (OFF, ON)))
    assert config.memory == MemorySettings(
        enabled=True, max_index_tokens=2_000, recall_max=10, max_per_run=10
    )


@pytest.mark.parametrize(
    ("good", "wrong"),
    [
        ("[memory]\n", "[memories]\n"),
        ("enabled = false\n", ""),
        ("enabled = false\n", 'enabled = "no"\n'),
        ("max_index_tokens = 2_000\n", "max_index_tokens = 499\n"),
        ("max_index_tokens = 2_000\n", "max_index_tokens = 8_001\n"),
        ("recall_max = 10\n", "recall_max = 0\n"),
        ("recall_max = 10\n", "recall_max = 21\n"),
        ("max_per_run = 10\n", "max_per_run = 0\n"),
        ("max_per_run = 10\n", "max_per_run = 51\n"),
        ("max_per_run = 10\n", "max_per_run = 10\nsearch = true\n"),
    ],
)
def test_a_memory_setting_that_does_not_fit_is_refused(
    tmp_path: Path, good: str, wrong: str
) -> None:
    with pytest.raises(ValueError):
        load_config(written(tmp_path, (good, wrong)))


@pytest.mark.parametrize(
    ("name", "edge"),
    [
        ("max_index_tokens", 500),
        ("max_index_tokens", 8_000),
        ("recall_max", 1),
        ("recall_max", 20),
        ("max_per_run", 1),
        ("max_per_run", 50),
    ],
)
def test_a_memory_setting_at_the_edge_of_its_range_is_taken(
    tmp_path: Path, name: str, edge: int
) -> None:
    # The [sub_runs] table has a max_per_run of its own, before [memory].
    memory = GOOD[GOOD.index("[memory]") :]
    line = re.search(rf"^{name} = .*\n", memory, re.MULTILINE)
    assert line is not None
    config = load_config(
        written(tmp_path, (OFF, ON), (line.group(), f"{name} = {edge}\n"))
    )
    assert getattr(config.memory, name) == edge


def test_the_front_counts_the_whole_budget_of_the_index_when_memory_is_on(
    tmp_path: Path,
) -> None:
    # At 4 bytes a token the built-in tools' front is about 2,200 tokens,
    # under a quarter of a limit of 12,000. The index's 2,000 more take it
    # over, and the refusal says the budget is in it.
    least = (
        ("max_prompt_tokens = 100_000", "max_prompt_tokens = 12_000"),
        ("estimate_bytes_per_token = 2", "estimate_bytes_per_token = 4"),
    )
    assert load_config(written(tmp_path, *least)).memory.enabled is False
    with pytest.raises(
        ValueError,
        match="under four times the front's estimate of 4...,"
        " which counts memory.max_index_tokens of 2000",
    ):
        load_config(written(tmp_path, *least, (OFF, ON)))


def test_a_skill_that_fits_only_without_the_index_is_left_out(tmp_path: Path) -> None:
    # At 50 permille one result's share of the room is about 4,770 tokens
    # with memory off, and 4,615 with the index's 2,000 and memory's three
    # tool specs in the front, the explorer's in both. A body of
    # 9,200 bytes is a result of 4,702 tokens with its wrapper and the
    # repeat warning, at 2 bytes a token, so it fits only the first. Each
    # tool text moves both shares a little, so the second is not spelt out.
    write_skill(tmp_path / "own", "long", body="x" * 9_200)
    fifty = ("result_permille = 250", "result_permille = 50")
    off = load_config(written(tmp_path, fifty))
    assert [skill.name for skill in off.own.skills] == ["long"]
    on = load_config(written(tmp_path, fifty, (OFF, ON)))
    assert on.own.skills == ()
    assert re.search(r"about 4702 tokens, over the 4[56]\d\d that", on.own.refused[0])


def test_the_settings_file_in_the_repo_has_memory_on() -> None:
    config = load_config(REPO / "lamplighter.toml")
    assert config.memory == MemorySettings(
        enabled=True, max_index_tokens=2_000, recall_max=10, max_per_run=10
    )
