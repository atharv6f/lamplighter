"""The fit check: the job file's first fit on a made-up dataset, timed, nothing kept."""

import io
import json
import math
from collections.abc import Mapping
from pathlib import Path

import pytest

from lamplighter.app.code_revision import REPO_ROOT
from lamplighter.app.screen_files import read_job_file
from lamplighter.app.screen_fit_check import CheckParts, fit_check
from lamplighter.app.screen_fit_run import RunParts, adapter_folder
from lamplighter.core import screen_prompt
from lamplighter.ports import Failure
from scripts.made_up_fit_data import ROWS, made_up_rows, write_folder
from tests.fake_clock import FakeClock
from tests.made_up_fit import MadeUpFit
from tests.screen_kit import BASES, made_up_home

JOB_FILE = REPO_ROOT / "bench" / "screen" / "job.toml"


class Checking:
    """The screen's folder with its bases, a made-up dataset, and the made-up script."""

    def __init__(self, tmp_path: Path) -> None:
        self.home = tmp_path / "screen"
        made_up_home(self.home)
        self.dataset = tmp_path / "made-up-data"
        write_folder(self.dataset)
        self.script = MadeUpFit()
        self.clock = FakeClock()
        self.out = io.StringIO()

    def run_parts(self) -> RunParts:
        def timed(
            python: Path, script: Path, words: list[str], env: Mapping[str, str]
        ) -> tuple[int, str]:
            # The made-up training takes 36 s, on the fake clock.
            self.clock.seconds += 36.0
            return self.script(python, script, words, env)

        return RunParts(
            self.home, Path("/made-up/scripts"), "/made-up", timed, self.clock
        )

    def check(self) -> Failure | None:
        parts = CheckParts(self.run_parts(), JOB_FILE, self.out)
        return fit_check(self.dataset, parts)


@pytest.fixture
def checking(tmp_path: Path) -> Checking:
    return Checking(tmp_path)


def test_the_check_prints_the_adapter_the_drops_and_the_time_and_keeps_nothing(
    checking: Checking, tmp_path: Path
) -> None:
    assert checking.check() is None
    adapter, dropped, timed = checking.out.getvalue().splitlines()
    # The hash a fit of the same weights would keep: the made-up script's
    # weights name the fit's base and learning rate.
    trained = tmp_path / "trained"
    trained.mkdir()
    weights = "made-up weights of qwen3-0.6b-base 100"
    (trained / "adapters.safetensors").write_text(weights)
    job = read_job_file(JOB_FILE)
    assert not isinstance(job, Failure)
    found = adapter_folder(trained, job.job.lora, tmp_path / "laid-out")
    assert adapter == f"Adapter: {found}"
    assert dropped == "Rows dropped as too long: 0"
    assert timed == "Time per row trained: 100 ms, of 360"
    assert list((checking.home / "tmp").iterdir()) == []
    assert not (checking.home / "adapters").exists()


def test_a_check_that_fails_removes_its_folder(checking: Checking) -> None:
    checking.script.code = 3
    failure = checking.check()
    assert isinstance(failure, Failure)
    assert "stopped with code 3" in failure.message
    assert list((checking.home / "tmp").iterdir()) == []


def test_a_check_with_no_base_runs_nothing(checking: Checking) -> None:
    (checking.home / "bases" / f"{BASES['qwen3-0.6b-base']}.json").unlink()
    failure = checking.check()
    assert isinstance(failure, Failure)
    assert failure.message == "No base named qwen3-0.6b-base is on this Mac."
    assert checking.script.runs == []


def test_the_made_up_dataset_is_four_hundred_rows_each_its_own() -> None:
    rows = made_up_rows(ROWS)
    assert len({row["prompt"] for row in rows}) == ROWS
    assert {row["completion"] for row in rows} == {" yes", " no"}
    assert all(row["prompt"].startswith(screen_prompt("")[:20]) for row in rows)


def test_the_made_up_folder_holds_a_tenth_for_valid(tmp_path: Path) -> None:
    write_folder(tmp_path / "data")
    lines = {
        name: (tmp_path / "data" / f"{name}.jsonl").read_text().splitlines()
        for name in ("train", "valid")
    }
    assert (len(lines["train"]), len(lines["valid"])) == (360, 40)


def test_the_time_is_per_row_trained_over_whole_batches(
    checking: Checking, tmp_path: Path
) -> None:
    # 90 train rows take 12 batches of 8, so 96 rows are trained.
    checking.dataset = tmp_path / "smaller"
    write_folder(checking.dataset, 100)
    assert checking.check() is None
    timed = checking.out.getvalue().splitlines()[-1]
    assert timed == "Time per row trained: 375 ms, of 96"


@pytest.mark.parametrize(
    ("change", "words"),
    [
        ({"code": 4}, "stopped with code 4"),
        ({"dropped_long": 5}, "rows were too long to train on"),
        ({"tokens_a_row": 1}, "tokens were trained over"),
        ({"train_loss": math.nan}, "a loss is not finite"),
        ({"printed": "Made-up progress only."}, "printed no counts"),
        ({"printed": '{"train": 1.5}'}, "counts are not whole numbers"),
    ],
)
def test_a_fit_that_fails_its_checks_is_refused_with_why(
    checking: Checking, change: dict[str, object], words: str
) -> None:
    for name, value in change.items():
        setattr(checking.script, name, value)
    failure = checking.check()
    assert isinstance(failure, Failure)
    assert failure.message.startswith("The fit qwen3-0.6b-base-lr100 ")
    assert words in failure.message
    assert checking.out.getvalue() == ""


def test_the_script_is_given_the_fit_s_settings_offline(checking: Checking) -> None:
    assert checking.check() is None
    python, script, words, env = checking.script.runs[0]
    assert python == checking.home / "env" / "bin" / "python"
    assert script == Path("/made-up/scripts/screen_fit.py")
    work = checking.home / "tmp" / "fit-check"
    assert words == [str(work / "settings.json"), str(work / "losses.jsonl")]
    assert env == {
        "HOME": "/made-up",
        "PATH": f"{checking.home / 'env' / 'bin'}:/usr/bin:/bin",
        "HF_HUB_OFFLINE": "1",
        "TRANSFORMERS_OFFLINE": "1",
    }


def test_the_laid_out_adapter_holds_only_the_weights_and_three_keys(
    tmp_path: Path,
) -> None:
    trained = tmp_path / "trained"
    trained.mkdir()
    (trained / "adapters.safetensors").write_text("made-up weights")
    (trained / "adapter_config.json").write_text('{"model": "/Users/made-up/base"}')
    job = read_job_file(JOB_FILE)
    assert not isinstance(job, Failure)
    found = adapter_folder(trained, job.job.lora, tmp_path / "laid-out")
    assert isinstance(found, str)
    folder = tmp_path / "laid-out"
    assert sorted(p.name for p in folder.iterdir()) == [
        "adapter_config.json",
        "adapters.safetensors",
    ]
    config = json.loads((folder / "adapter_config.json").read_text())
    assert config == {
        "fine_tune_type": "lora",
        "num_layers": -1,
        "lora_parameters": {
            "rank": 8,
            "scale": 2.0,
            "dropout": 0.05,
            "keys": [
                "self_attn.q_proj",
                "self_attn.k_proj",
                "self_attn.v_proj",
                "self_attn.o_proj",
                "mlp.gate_proj",
                "mlp.up_proj",
                "mlp.down_proj",
            ],
        },
    }
