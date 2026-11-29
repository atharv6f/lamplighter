"""A fit's settings as the ledger keeps them, and what its losses file says. Pure."""

import json
import math
from dataclasses import dataclass
from typing import cast

from lamplighter.core.screen_job import ScreenFit, ScreenJob
from lamplighter.ports import JsonObject

# More long rows dropped than this, in each 1,000, and the fit is refused:
# the dataset no longer matches what the job fixed.
MOST_DROPPED_PERMILLE = 10
# Each row trains its one-token answer and one padding target after it.
LEAST_TOKENS_A_ROW = 2


@dataclass(frozen=True, slots=True)
class FitCounts:
    """What the training script printed: rows kept, rows dropped, and steps run."""

    train: int
    valid: int
    dropped_long: int
    iters: int


@dataclass(frozen=True, slots=True)
class FitLosses:
    """The last losses in millionths, the last token count, and the peak memory."""

    last_train_loss_micro: int
    last_valid_loss_micro: int
    trained_tokens: int
    peak_memory_mb: int


def fit_settings(job: ScreenJob, fit: ScreenFit) -> JsonObject:
    """Give what one fit trains with, all whole numbers, as its row keeps them."""
    lora, training = job.lora, job.training
    return {
        "fit": fit.name,
        "base": fit.base,
        "learning_rate_ppm": fit.learning_rate_ppm,
        "seed": job.seed,
        "rank": lora.rank,
        "scale_permille": lora.scale_permille,
        "dropout_permille": lora.dropout_permille,
        "num_layers": lora.num_layers,
        "keys": list(lora.keys),
        "batch_size": training.batch,
        "passes": training.passes,
        "max_seq_length": training.max_seq_length,
        "mask_prompt": training.mask_prompt,
        "val_batches": training.val_batches,
        "steps_per_report": training.steps_per_report,
        "steps_per_eval": training.steps_per_eval,
    }


def read_counts(printed: str) -> FitCounts | str:
    """Read the script's last printed line, or say why it cannot be read."""
    lines = printed.strip().splitlines()
    try:
        plain = cast(object, json.loads(lines[-1] if lines else ""))
    except ValueError:
        return "the training script printed no counts"
    found = cast(dict[str, object], plain) if isinstance(plain, dict) else {}
    values = [found.get(key) for key in ("train", "valid", "dropped_long", "iters")]
    if not all(type(value) is int for value in values):
        return "the training script's counts are not whole numbers"
    return FitCounts(*cast(list[int], values))


def read_losses(text: str) -> FitLosses | str:
    """Read the losses file's last losses and counts, or say why the fit fails.

    A loss that is not finite fails the fit, wherever it is in the file.
    """
    train: list[float] = []
    valid: list[float] = []
    tokens: list[int] = []
    memory: list[float] = []
    for line in text.splitlines():
        row = cast(dict[str, object], json.loads(line))
        if row.get("kind") == "train":
            train.append(float(cast(float, row["train_loss"])))
            tokens.append(int(cast(int, row["trained_tokens"])))
            memory.append(float(cast(float, row["peak_memory"])))
        elif row.get("kind") == "valid":
            valid.append(float(cast(float, row["val_loss"])))
    if not train or not valid:
        return "the losses file holds no train or no valid loss"
    if not all(math.isfinite(loss) for loss in (*train, *valid)):
        return "a loss is not finite"
    return FitLosses(
        last_train_loss_micro=round(train[-1] * 1_000_000),
        last_valid_loss_micro=round(valid[-1] * 1_000_000),
        trained_tokens=tokens[-1],
        peak_memory_mb=round(max(memory) * 1_000),
    )


def fit_refusal(counts: FitCounts, losses: FitLosses, batch_size: int) -> str | None:
    """Say why a fit that ran is refused, or None.

    Too many long rows dropped means the data is not what the job fixed.
    Too few tokens trained means the rows held no answer to learn.
    """
    rows = counts.train + counts.valid + counts.dropped_long
    if counts.dropped_long * 1_000 > MOST_DROPPED_PERMILLE * rows:
        return f"{counts.dropped_long:,} of {rows:,} rows were too long to train on"
    trained = counts.iters * batch_size
    if losses.trained_tokens < LEAST_TOKENS_A_ROW * trained:
        return (
            f"only {losses.trained_tokens:,} tokens were trained over {trained:,} rows"
        )
    return None
