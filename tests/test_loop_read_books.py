"""The improvement calls read the loop from the same books at every call."""

from pathlib import Path

import pytest

from lamplighter.adapters import FakeSecrets
from lamplighter.app import main
from lamplighter.ports import Failure
from tests.config_kit import loaded, settings_file
from tests.fake_clock import FakeClock

BENCH_SETTINGS = """\
dir = "~/made-up-bench"
shell_path = "/usr/bin:/bin"
run_set_max_micro_dollars = 30_000_000
tier_run_set_max_micro_dollars = 80_000_000
concurrent_trials = 4
"""


def _bench_at(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    # A made-up bench, with its folder in a made-up home.
    home = tmp_path / "home"
    (home / "made-up-bench").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    bench = tmp_path / "bench"
    bench.mkdir()
    (bench / "bench.toml").write_text(BENCH_SETTINGS)
    monkeypatch.setattr(main, "BENCH", bench)
    return home / "made-up-bench"


def test_each_call_reads_the_same_books(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A book keeps the rows it parsed: a new book at each call parsed the
    # bench's whole ledger again at every status.
    _bench_at(tmp_path, monkeypatch)
    config = loaded(tmp_path)
    built = main.loop_built(
        settings_file(tmp_path), config, FakeClock(), FakeSecrets({})
    )
    first = built.read()
    again = built.read()
    assert not isinstance(first, Failure), first
    assert not isinstance(again, Failure), again
    assert first.ledger is not None
    assert first.ledger is again.ledger
    assert first.rollout is again.rollout
    assert first.configs is again.configs


def test_a_moved_bench_folder_gets_a_book_of_its_own(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = _bench_at(tmp_path, monkeypatch)
    built = main.loop_built(
        settings_file(tmp_path), loaded(tmp_path), FakeClock(), FakeSecrets({})
    )
    first = built.read()
    moved = folder.with_name("moved-bench")
    moved.mkdir()
    text = BENCH_SETTINGS.replace("made-up-bench", "moved-bench")
    (tmp_path / "bench" / "bench.toml").write_text(text)
    again = built.read()
    assert not isinstance(first, Failure), first
    assert not isinstance(again, Failure), again
    assert first.ledger is not again.ledger
    assert again.ledger is not None
