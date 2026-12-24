"""Reads what a GGUF file says about its model, from the header before the weights.

GGUF is the format llama.cpp runs. Its layout is described at
https://github.com/ggml-org/ggml/blob/master/docs/gguf.md: a magic word, a
version, two counts, then each field as a name, a type and a value, then
what each block of weights is called and where it starts. A
file may come from anyone, so every length in it is checked against the
bytes the file has before anything is read by it.
"""

import os
import struct
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

_MAGIC = b"GGUF"
# Version 1 had shorter counts, and no app writes it any more.
_VERSIONS = (2, 3)
_STRING, _ARRAY = 8, 9
# How `struct` reads each type of one value, by its number in the format.
_ONE: dict[int, str] = {
    0: "<B",
    1: "<b",
    2: "<H",
    3: "<h",
    4: "<I",
    5: "<i",
    6: "<f",
    7: "<?",
    10: "<Q",
    11: "<q",
    12: "<d",
}

# The table some models look each word up in, beside their weights. llama.cpp
# reads its rows from the disk as it needs them when it is larger than this,
# by the help of its `--lazy-mode`, and holds a smaller one in memory.
_TABLE = "per_layer_token_embd.weight"
_LARGE_TABLE = 4 * 1024**3

type Value = str | int | float | bool


@dataclass(frozen=True, slots=True)
class ModelHeader:
    """What a file says of its model.

    `kind` is the model's architecture, by the name llama.cpp has for it, or
    None. `window` is the most tokens the model takes, or None when the file does
    not say. `template` is the text that turns a chat into a prompt, empty
    when there is none. `chats` is False for a file that is no chat model:
    one that makes embeddings, or the part that reads pictures for another or
    guesses its next words.
    """

    kind: str | None
    window: int | None
    template: str
    chats: bool


def is_draft(kind: object) -> bool:
    """Say whether this architecture is a small model that only speeds up another.

    It guesses the other's next words, and answers nothing by itself.
    """
    return isinstance(kind, str) and (
        kind in ("dflash", "eagle3") or kind.endswith("-assistant")
    )


def read_header(path: Path) -> ModelHeader | None:
    """Read the file's header, or give None for a file that is no whole GGUF."""
    try:
        with path.open("rb") as file:
            data = _Bytes(file, os.fstat(file.fileno()).st_size)
            _tensor_count(data)
            fields = _fields(data)
    except (OSError, ValueError):
        return None
    kind = fields.get("general.architecture")
    window = fields.get(f"{kind}.context_length")
    template = fields.get("tokenizer.chat_template")
    return ModelHeader(
        kind=kind if isinstance(kind, str) else None,
        window=window if isinstance(window, int) else None,
        template=template if isinstance(template, str) else "",
        chats=fields.get("general.type", "model") == "model"
        and kind != "clip"
        and not is_draft(kind)
        and f"{kind}.pooling_type" not in fields,
    )


def table_bytes(path: Path) -> int:
    """Give the bytes of this file that stay on the disk while its model runs.

    They are those of its lookup table, and 0 where it has none or a small one.
    """
    try:
        with path.open("rb") as file:
            data = _Bytes(file, os.fstat(file.fileno()).st_size)
            count = _tensor_count(data)
            _fields(data)
            starts = dict(_tensor(data) for _ in range(count))
    except (OSError, ValueError):
        return 0
    if _TABLE not in starts:
        return 0
    # Each block ends where the next one starts, and the last with the file.
    later = [start for start in starts.values() if start > starts[_TABLE]]
    size = min(later, default=data.left) - starts[_TABLE]
    return size if size > _LARGE_TABLE else 0


class _Bytes:
    # The file, read forward only, with what is left of it known.

    def __init__(self, file: BinaryIO, size: int) -> None:
        self._file = file
        self._left = size

    @property
    def left(self) -> int:
        return self._left

    def take(self, count: int) -> bytes:
        if count > self._left:
            raise ValueError("the file ends before its header does")
        self._left -= count
        taken = self._file.read(count)
        if len(taken) != count:
            # It was cut while it was read.
            raise ValueError("the file ends before its header does")
        return taken

    def skip(self, count: int) -> None:
        if count > self._left:
            raise ValueError("the file ends before its header does")
        self._left -= count
        self._file.seek(count, os.SEEK_CUR)

    def one(self, layout: str) -> int | float | bool:
        return struct.unpack(layout, self.take(struct.calcsize(layout)))[0]

    def count(self) -> int:
        return int(self.one("<Q"))

    def text(self) -> str:
        return self.take(self.count()).decode("utf-8", "replace")


def _tensor_count(data: _Bytes) -> int:
    """Read the start of the file, up to how many blocks of weights it has."""
    if data.take(len(_MAGIC)) != _MAGIC or data.one("<I") not in _VERSIONS:
        raise ValueError("this is no GGUF file")
    return data.count()


def _tensor(data: _Bytes) -> tuple[str, int]:
    """Read what one block of weights is called, and where it starts.

    That is counted from the end of the header.
    """
    name = data.text()
    dimensions = int(data.one("<I"))
    # A size for each dimension, then the type of its numbers.
    data.skip(dimensions * struct.calcsize("<Q") + struct.calcsize("<I"))
    return name, data.count()


def _fields(data: _Bytes) -> dict[str, Value | None]:
    found: dict[str, Value | None] = {}
    for _ in range(data.count()):
        name = data.text()
        found[name] = _value(data)
    return found


def _value(data: _Bytes) -> Value | None:
    """Read one value, or pass over a list and give None."""
    kind = int(data.one("<I"))
    if kind == _STRING:
        return data.text()
    if kind == _ARRAY:
        _pass_over(data)
        return None
    if kind not in _ONE:
        raise ValueError(f"a field has the unknown type {kind}")
    return data.one(_ONE[kind])


def _pass_over(data: _Bytes) -> None:
    # The longest are the model's words, a few hundred thousand of them.
    kind, count = int(data.one("<I")), data.count()
    if kind == _STRING:
        for _ in range(count):
            data.skip(data.count())
    elif kind in _ONE:
        data.skip(count * struct.calcsize(_ONE[kind]))
    else:
        raise ValueError(f"a list holds the unknown type {kind}")
