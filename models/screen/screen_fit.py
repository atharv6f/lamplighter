"""Trains one LoRA adapter of the screen, in the screen's env. Run by `screen fit`.

    <env>/bin/python -I screen_fit.py SETTINGS LOSSES

SETTINGS is the fit's JSON, of whole numbers and paths, as the harness
wrote it. Each training and valid report goes to LOSSES as one JSON
line, flushed, and the last line printed is one JSON object: the rows
kept and dropped, and the steps run. MLX-LM's progress goes to standard
error, so it is seen as it goes. Exit 4 means the adapter has a weight
that is not finite.
"""

import json
import math
import sys
import types
from pathlib import Path

import mlx.core as mx
import numpy as np
from mlx_lm import lora
from mlx_lm.tuner.datasets import CompletionsDataset, load_dataset
from mlx_lm.tuner.trainer import TrainingCallback
from mlx_lm.utils import load

NOT_FINITE = 4


class JsonLines(TrainingCallback):
    """Writes each training and valid report as one line, closed after each."""

    def __init__(self, path: str) -> None:
        self._path = path

    def on_train_loss_report(self, train_info: dict) -> None:
        self._write({"kind": "train", **train_info})

    def on_val_loss_report(self, val_info: dict) -> None:
        self._write({"kind": "valid", **val_info})

    def _write(self, row: dict) -> None:
        # Opened for each report, so every line is on disk once written.
        with open(self._path, "a", encoding="utf-8") as lines:
            lines.write(json.dumps(row, sort_keys=True) + "\n")


def kept_rows(source: Path, target: Path, tokenizer, longest: int) -> dict:
    """Copy train and valid without the rows of `longest` tokens or more.

    MLX-LM cuts a longer row from its end, which loses its answer, and a
    batch of such rows has no target: its loss is 0 over 0, and the NaN
    reaches every weight with an exit code of 0.
    """
    target.mkdir(parents=True)
    counts = {"dropped_long": 0}
    for name in ("train", "valid"):
        lines = (source / f"{name}.jsonl").read_text(encoding="utf-8").splitlines()
        rows = [json.loads(line) for line in lines]
        reader = CompletionsDataset(rows, tokenizer, "prompt", "completion", True)
        kept = [
            line
            for line, row in zip(lines, rows, strict=True)
            if len(reader.process(row)[0]) < longest
        ]
        counts["dropped_long"] += len(lines) - len(kept)
        counts[name] = len(kept)
        (target / f"{name}.jsonl").write_text("".join(f"{line}\n" for line in kept))
    return counts


def training_args(settings: dict, train_rows: int) -> types.SimpleNamespace:
    """Give MLX-LM's arguments: its defaults, with the fit's settings over them."""
    iters = max(1, math.ceil(train_rows * settings["passes"] / settings["batch_size"]))
    chosen = {
        "model": settings["model"],
        "train": True,
        "data": settings["data"],
        "adapter_path": settings["adapter_path"],
        "fine_tune_type": "lora",
        "num_layers": settings["num_layers"],
        "lora_parameters": {
            "rank": settings["rank"],
            "scale": settings["scale_permille"] / 1000,
            "dropout": settings["dropout_permille"] / 1000,
            "keys": settings["keys"],
        },
        "batch_size": settings["batch_size"],
        "iters": iters,
        "learning_rate": settings["learning_rate_ppm"] / 1_000_000,
        "mask_prompt": settings["mask_prompt"],
        "val_batches": settings["val_batches"],
        "steps_per_report": settings["steps_per_report"],
        "steps_per_eval": settings["steps_per_eval"],
        # Above the steps run, so no checkpoint is written: the only weights
        # file is the final adapters.safetensors.
        "save_every": iters + 1,
        "seed": settings["seed"],
        "max_seq_length": settings["max_seq_length"],
    }
    return types.SimpleNamespace(**{**lora.CONFIG_DEFAULTS, **chosen})


def all_finite(path: Path) -> bool:
    """Say whether every tensor of the adapter is finite."""
    return all(bool(mx.all(mx.isfinite(t)).item()) for t in mx.load(str(path)).values())


def main(settings_path: str, losses_path: str) -> int:
    """Train the fit, and give the exit code."""
    report = sys.stdout
    # MLX-LM's console prints to standard output, which the harness reads.
    sys.stdout = sys.stderr
    settings = json.loads(Path(settings_path).read_text(encoding="utf-8"))
    np.random.seed(settings["seed"])
    model, tokenizer = load(settings["model"])
    dataset, data = Path(settings["dataset"]), Path(settings["data"])
    counts = kept_rows(dataset, data, tokenizer, settings["max_seq_length"])
    args = training_args(settings, counts["train"])
    train_set, valid_set, _ = load_dataset(args, tokenizer)
    lora.train_model(args, model, train_set, valid_set, JsonLines(losses_path))
    if not all_finite(Path(settings["adapter_path"]) / "adapters.safetensors"):
        return NOT_FINITE
    print(json.dumps({**counts, "iters": args.iters}, sort_keys=True), file=report)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], sys.argv[2]))
