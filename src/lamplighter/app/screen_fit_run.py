"""Runs one fit of the screen in its env, checks what it gave, and lays out its adapter.

`screen fit` and `screen fit-check` both train through here, so the
check's adapter hash is the hash a fit of the same data would keep.
"""

import json
from dataclasses import dataclass
from pathlib import Path

from lamplighter.adapters import flush_folder, write_flushed
from lamplighter.app.screen_python import RunPython
from lamplighter.app.weights_hash import weights_hash
from lamplighter.core import (
    FitCounts,
    FitLosses,
    LoraSettings,
    ScreenFit,
    ScreenJob,
    fit_refusal,
    fit_settings,
    read_counts,
    read_losses,
)
from lamplighter.ports import Clock, Failure

_SOURCE = "screen fit"


@dataclass(frozen=True, slots=True)
class RunParts:
    """What a fit runs with.

    `home` is the screen's folder, `scripts` the checkout's folder of the
    screen's scripts, and `user_home` your home folder.
    """

    home: Path
    scripts: Path
    user_home: str
    run_python: RunPython
    clock: Clock


@dataclass(frozen=True, slots=True)
class RanFit:
    """A fit that ran and passed its checks: its counts, losses and time."""

    counts: FitCounts
    losses: FitLosses
    losses_text: str
    ms: int


def run_fit(
    work: Path,
    job: ScreenJob,
    fit: ScreenFit,
    base: str,
    dataset: Path,
    parts: RunParts,
) -> RanFit | Failure:
    """Train the fit in `work` on the base's folder and the dataset's.

    The run is refused when the script stops with another code than 0,
    when it dropped too many long rows, when a loss is not finite, or when
    too few tokens were trained.
    """
    work.mkdir(mode=0o700, parents=True)
    written = {
        **fit_settings(job, fit),
        "model": str(parts.home / "bases" / base),
        "dataset": str(dataset),
        "data": str(work / "data"),
        "adapter_path": str(work / "adapter"),
    }
    (work / "settings.json").write_text(json.dumps(written, sort_keys=True))
    started = parts.clock.monotonic()
    code, printed = parts.run_python(
        parts.home / "env" / "bin" / "python",
        parts.scripts / "screen_fit.py",
        [str(work / "settings.json"), str(work / "losses.jsonl")],
        {
            "HOME": parts.user_home,
            "PATH": f"{parts.home / 'env' / 'bin'}:/usr/bin:/bin",
            "HF_HUB_OFFLINE": "1",
            "TRANSFORMERS_OFFLINE": "1",
        },
    )
    ms = round((parts.clock.monotonic() - started) * 1000)
    if code != 0:
        return _refused(f"The fit {fit.name} stopped with code {code}.")
    counts = read_counts(printed)
    if isinstance(counts, str):
        return _refused(f"The fit {fit.name} is refused: {counts}.")
    text = (work / "losses.jsonl").read_text(encoding="utf-8")
    losses = read_losses(text)
    if isinstance(losses, str):
        return _refused(f"The fit {fit.name} is refused: {losses}.")
    refused = fit_refusal(counts, losses, job.training.batch)
    if refused is not None:
        return _refused(f"The fit {fit.name} is refused: {refused}.")
    return RanFit(counts, losses, text, ms)


def adapter_folder(trained: Path, lora: LoraSettings, folder: Path) -> str | Failure:
    """Lay out the trained adapter as the server reads it, and give its hash.

    Only the weights and the three keys of the config the server reads
    are kept, so the folder holds no path of this Mac and the same
    training gives the same hash.
    """
    folder.mkdir(mode=0o700, parents=True)
    weights = "adapters.safetensors"
    write_flushed(folder / weights, (trained / weights).read_bytes())
    config = {
        "fine_tune_type": "lora",
        "num_layers": lora.num_layers,
        "lora_parameters": {
            "rank": lora.rank,
            "scale": lora.scale_permille / 1000,
            "dropout": lora.dropout_permille / 1000,
            "keys": list(lora.keys),
        },
    }
    write_flushed(
        folder / "adapter_config.json", json.dumps(config, sort_keys=True).encode()
    )
    flush_folder(folder)
    return weights_hash(folder)


def _refused(message: str) -> Failure:
    return Failure(kind="invalid_input", effect="none", message=message, source=_SOURCE)
