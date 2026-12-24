"""What is read from the header of a model file, and what is no model file."""

import struct
from pathlib import Path

import pytest

from lamplighter.adapters.model_files.gguf import ModelHeader, read_header
from tests.model_files.made_up_gguf import CHAT, FIELDS, Field, header, text, write


def of(folder: Path, raw: bytes) -> ModelHeader | None:
    path = folder / "made.gguf"
    path.write_bytes(raw)
    return read_header(path)


@pytest.mark.parametrize("version", [2, 3])
def test_the_window_and_the_template_are_read(tmp_path: Path, version: int) -> None:
    found = of(tmp_path, header(version=version))
    assert found == ModelHeader("made", window=131_072, template=CHAT, chats=True)


def test_what_a_file_does_not_say_is_not_made_up(tmp_path: Path) -> None:
    found = of(tmp_path, header({"general.architecture": "made"}))
    assert found == ModelHeader("made", window=None, template="", chats=True)
    nameless = of(tmp_path, header({"made.number": 7}))
    assert nameless is not None and nameless.kind is None


@pytest.mark.parametrize(
    "field",
    [
        {"general.type": "mmproj"},
        {"general.type": "adapter"},
        {"general.architecture": "clip"},
        {"general.architecture": "dflash"},
        {"general.architecture": "eagle3"},
        {"general.architecture": "made-assistant"},
        {"made.pooling_type": 1},
    ],
)
def test_a_file_that_is_no_chat_model_says_so(
    tmp_path: Path, field: dict[str, Field]
) -> None:
    found = read_header(write(tmp_path / "made.gguf", field))
    assert found is not None and not found.chats


ONE_FIELD = b"GGUF" + struct.pack("<IQQ", 3, 0, 1) + text("made")
FAR = 2**63


@pytest.mark.parametrize(
    "raw",
    [
        b"",
        b"GGML" + header()[4:],
        header(version=1),
        header(version=4),
        # Cut in a text, in a list and in a number.
        header()[:-1],
        header(dict(list(FIELDS.items())[:6]))[:-9],
        header({"made.number": 7})[:-2],
        header({"made.numbers": [0.5, 1.0]})[:-1],
        # A length far beyond the file is refused, and never asked memory for.
        ONE_FIELD + struct.pack("<IQ", 8, FAR),
        ONE_FIELD + struct.pack("<IIQ", 9, 4, FAR),
        ONE_FIELD + struct.pack("<IIQQ", 9, 8, FAR, FAR),
        # Types the format does not have.
        ONE_FIELD + struct.pack("<IQ", 13, 0),
        ONE_FIELD + struct.pack("<IIQ", 9, 13, 0),
        ONE_FIELD + struct.pack("<IIQ", 9, 9, 0),
    ],
)
def test_a_file_that_is_no_whole_gguf_gives_nothing(tmp_path: Path, raw: bytes) -> None:
    assert of(tmp_path, raw) is None


def test_a_file_that_is_not_there_gives_nothing(tmp_path: Path) -> None:
    assert read_header(tmp_path / "gone.gguf") is None
