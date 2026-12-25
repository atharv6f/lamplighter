"""Finds the model files in the folders where apps on this Mac keep them."""

import dataclasses
import os
from collections.abc import Iterable, Iterator, Sequence
from pathlib import Path

from lamplighter.adapters.model_file_names import (
    is_beside,
    is_first,
    is_projector,
    named,
    parts_of,
)
from lamplighter.adapters.model_files.gguf import read_header, table_bytes
from lamplighter.ports import FoundModel

# Where LM Studio keeps its models. The second is where it did before 2025.
LM_STUDIO_FOLDERS = (".lmstudio/models", ".cache/lm-studio/models")
# Under your home folder. Hugging Face's own cache is also llama.cpp's, which
# had one of its own before.
MODEL_FOLDERS = (
    "lamplighter-handtest-models/downloads",
    ".cache/huggingface/hub",
    "Library/Caches/llama.cpp",
    *LM_STUDIO_FOLDERS,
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
        model = model_file(path)
        if model is not None:
            label, quant = named(path)
            found.append((label, quant, model))
    return tuple(sorted(_labelled(found), key=lambda model: (model.label, model.name)))


def _first_files(folders: Iterable[Path]) -> Iterator[Path]:
    for folder in folders:
        for root, below, files in os.walk(folder):
            below.sort()
            yield from filter(is_first, (Path(root) / name for name in files))


def model_file(path: Path) -> FoundModel | None:
    """Give the chat model whose first file this is, or None for any other file.

    One with a part missing is no whole model, and gives None too.
    """
    if is_beside(path):
        # The header of a part that guesses ahead is that of its whole model.
        return None
    size = _size(path)
    header = None if size is None else read_header(path)
    if header is None or not header.chats:
        return None
    return FoundModel(
        name=str(path),
        label=path.stem,
        size_bytes=size,
        window=header.window,
        # A template that never mentions tools has no words for a call.
        tools="tools" in header.template,
        on_this_mac=True,
        images=projector_of(path) is not None,
        table_bytes=sum(table_bytes(file) for file in parts_of(path)),
    )


def projector_of(path: Path) -> Path | None:
    """Give the file that lets this model see images, or None when it has none.

    It is the one beside the model. Where the folder holds other models too,
    nothing says whose it is, and a model given another's does not start.
    """
    try:
        files = sorted(path.parent.iterdir())
    except OSError:
        return None
    label = named(path)[0]
    models = (file for file in files if is_first(file) and not is_beside(file))
    if any(named(model)[0] != label for model in models):
        return None
    return next((file for file in files if is_projector(file)), None)


def _size(path: Path) -> int | None:
    """Give the bytes of all the model's files, or None when one is missing."""
    try:
        return sum(file.stat().st_size for file in parts_of(path))
    except OSError:
        return None


def _labelled(found: Sequence[tuple[str, str, FoundModel]]) -> Iterator[FoundModel]:
    # Two sizes of one model differ only in how small they were made, so
    # that is said only then.
    labels = [label for label, _, _ in found]
    for label, quant, model in found:
        shown = f"{label} {quant}".strip() if labels.count(label) > 1 else label
        yield dataclasses.replace(model, label=shown)
