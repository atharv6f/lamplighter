"""Finds the model files in the folders where apps on this Mac keep them."""

import dataclasses
import os
import re
from collections.abc import Iterable, Iterator, Sequence
from pathlib import Path

from lamplighter.adapters.model_files.gguf import read_header
from lamplighter.ports import FoundModel

# Where LM Studio keeps its models. The second is where it did before 2025.
LM_STUDIO_FOLDERS = (".lmstudio/models", ".cache/lm-studio/models")
# Under your home folder. Hugging Face's own cache is also llama.cpp's, which
# had one of its own before.
MODEL_FOLDERS = (
    "lamplighter-models/downloads",
    ".cache/huggingface/hub",
    "Library/Caches/llama.cpp",
    *LM_STUDIO_FOLDERS,
)
_SUFFIX = ".gguf"
# A model too large for one file comes in parts named like this.
_PART = re.compile(r"(?P<stem>.+)-(?P<part>\d{5})-of-(?P<parts>\d{5})")
# How the numbers of a model were made smaller, after its name.
_QUANT = re.compile(
    r"[-.](?P<quant>(?:UD-)?(?:I?Q\d\w*|T?Q\d\w*|BF16|FP?16|FP?32|MXFP4\w*))",
    re.IGNORECASE,
)


def model_files(home: Path, folders: Sequence[str]) -> tuple[FoundModel, ...]:
    """Give each whole chat model in these folders of your home, by its label.

    A model's `name` is the path of its file, the first of them when it
    comes in parts. A model that two folders lead to is given once. A
    folder or a file that cannot be read is passed over.
    """
    seen: set[Path] = set()
    found: list[tuple[str, str, FoundModel]] = []
    for path in _first_files(home / folder for folder in folders):
        real = path.resolve()
        if real in seen:
            continue
        seen.add(real)
        stem = _stem(path)
        model = _model(path, stem)
        if model is not None:
            label, quant = _named(stem)
            found.append((label, quant, model))
    return tuple(sorted(_labelled(found), key=lambda model: (model.label, model.name)))


def _first_files(folders: Iterable[Path]) -> Iterator[Path]:
    for folder in folders:
        for root, below, files in os.walk(folder):
            below.sort()
            for name in files:
                path = Path(root) / name
                part = _PART.fullmatch(path.stem)
                if path.suffix != _SUFFIX:
                    continue
                if part is None or int(part["part"]) == 1:
                    yield path


def _model(path: Path, stem: str) -> FoundModel | None:
    size = _size(path)
    header = None if size is None else read_header(path)
    if header is None or not header.chats:
        return None
    return FoundModel(
        name=str(path),
        label=stem,
        size_bytes=size,
        window=header.window,
        # A template that never mentions tools has no words for a call.
        tools="tools" in header.template,
        on_this_mac=True,
    )


def _size(path: Path) -> int | None:
    """Give the bytes of all the model's files, or None when one is missing."""
    part = _PART.fullmatch(path.stem)
    files = [path]
    if part is not None:
        files = [
            path.with_name(f"{part['stem']}-{number:05}-of-{part['parts']}{_SUFFIX}")
            for number in range(1, int(part["parts"]) + 1)
        ]
    try:
        return sum(file.stat().st_size for file in files)
    except OSError:
        return None


def _stem(path: Path) -> str:
    part = _PART.fullmatch(path.stem)
    return path.stem if part is None else part["stem"]


def _named(stem: str) -> tuple[str, str]:
    """Split a file's name into the model's own and how it was made smaller."""
    quant = _QUANT.search(stem)
    if quant is None:
        return _spaced(stem), ""
    return _spaced(stem[: quant.start()]), quant["quant"]


def _spaced(text: str) -> str:
    return re.sub(r"[-_]+", " ", text).strip()


def _labelled(found: Sequence[tuple[str, str, FoundModel]]) -> Iterator[FoundModel]:
    # Two sizes of one model differ only in how small they were made, so
    # that is said only then.
    labels = [label for label, _, _ in found]
    for label, quant, model in found:
        shown = f"{label} {quant}".strip() if labels.count(label) > 1 else label
        yield dataclasses.replace(model, label=shown)
