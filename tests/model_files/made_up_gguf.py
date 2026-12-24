"""Writes the header of a made-up GGUF file, as the format's page describes it."""

import struct
from collections.abc import Mapping
from pathlib import Path

type Field = str | bool | int | float | list[str] | list[float]

CHAT = "{% if tools %}{{ tools }}{% endif %}{{ messages }}"
FIELDS: dict[str, Field] = {
    "general.architecture": "made",
    "general.type": "model",
    # A few of the other types a header holds, before what is looked for.
    "general.file_type": 15,
    "general.quantized": True,
    "made.rope": 1.5,
    "tokenizer.ggml.tokens": ["a", "bc", ""],
    "tokenizer.ggml.scores": [0.5, 1.0],
    "made.context_length": 131_072,
    "tokenizer.chat_template": CHAT,
}


def header(
    fields: Mapping[str, Field] = FIELDS,
    version: int = 3,
    tensors: Mapping[str, int] | None = None,
) -> bytes:
    """Give the bytes of a header with these fields and no weights after it.

    `tensors` has where each block of weights is said to start.
    """
    blocks = tensors or {}
    body = b"".join(text(name) + value(each) for name, each in fields.items())
    # Two dimensions of a made-up size, and a made-up type.
    said = b"".join(
        text(name) + struct.pack("<IQQIQ", 2, 128, 7, 20, start)
        for name, start in blocks.items()
    )
    counts = struct.pack("<IQQ", version, len(blocks), len(fields))
    return b"GGUF" + counts + body + said


def text(words: str) -> bytes:
    raw = words.encode()
    return struct.pack("<Q", len(raw)) + raw


def value(each: Field) -> bytes:
    match each:
        case bool():
            return struct.pack("<I?", 7, each)
        case int():
            return struct.pack("<II", 4, each)
        case float():
            return struct.pack("<If", 6, each)
        case str():
            return struct.pack("<I", 8) + text(each)
        case list():
            words = [text(one) for one in each if isinstance(one, str)]
            numbers = [struct.pack("<f", one) for one in each if isinstance(one, float)]
            kind = 8 if words else 6
            return struct.pack("<IIQ", 9, kind, len(each)) + b"".join(words + numbers)


def write(path: Path, more: Mapping[str, Field] | None = None) -> Path:
    """Write a made-up model at the path, with these fields changed or added."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(header({**FIELDS, **(more or {})}))
    return path
