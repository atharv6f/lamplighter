"""A made-up training script for the screen's fits, run in place of the env's Python.

It does what `screen_fit.py` leaves behind: an adapter's weights in the
settings' `adapter_path`, a losses file, and one printed line of counts.
Its weights hold the fit's learning rate and base, so two fits differ.
A test changes what it gives to make a fit fail each way.
"""

import json
import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

_TRAIN = {"kind": "train", "train_loss": 0.25, "trained_tokens": 0, "peak_memory": 1.5}
_VALID = {"kind": "valid", "val_loss": 0.5}


@dataclass
class MadeUpFit:
    """The made-up script: what it was given, and what it gives."""

    code: int = 0
    dropped_long: int = 0
    tokens_a_row: int = 2
    train_loss: float = 0.25
    printed: str | None = None
    same_weights: bool = False
    runs: list[tuple[Path, Path, list[str], dict[str, str]]] = field(
        default_factory=list[tuple[Path, Path, list[str], dict[str, str]]]
    )

    def __call__(
        self, python: Path, script: Path, words: list[str], env: Mapping[str, str]
    ) -> tuple[int, str]:
        self.runs.append((python, script, words, dict(env)))
        settings = json.loads(Path(words[0]).read_text())
        if self.code != 0:
            return self.code, ""
        rows = _rows(Path(settings["dataset"]))
        # As the real script: enough steps for the passes over train.
        passes = settings["passes"]
        iters = max(1, math.ceil(rows["train"] * passes / settings["batch_size"]))
        adapter = Path(settings["adapter_path"])
        adapter.mkdir(parents=True)
        made = (
            "same"
            if self.same_weights
            else (f"{settings['base']} {settings['learning_rate_ppm']}")
        )
        (adapter / "adapters.safetensors").write_text(f"made-up weights of {made}")
        (adapter / "adapter_config.json").write_text(
            json.dumps({"model": settings["model"], "made_up": True})
        )
        trained = self.tokens_a_row * iters * settings["batch_size"]
        lines = [
            {**_TRAIN, "train_loss": self.train_loss, "trained_tokens": trained},
            _VALID,
        ]
        Path(words[1]).write_text("".join(json.dumps(x) + "\n" for x in lines))
        counts = {**rows, "dropped_long": self.dropped_long, "iters": iters}
        said = "Made-up progress.\n" + json.dumps(counts)
        return 0, said if self.printed is None else self.printed


def _rows(dataset: Path) -> dict[str, int]:
    return {
        name: len((dataset / f"{name}.jsonl").read_text().splitlines())
        for name in ("train", "valid")
    }
