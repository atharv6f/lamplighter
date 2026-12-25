"""The look_at_page tool, and how the core gives it the file a number names."""

import asyncio
from pathlib import Path

import pytest

from lamplighter.adapters import FakePdfReader
from lamplighter.adapters.in_memory import InMemoryBlobStore
from lamplighter.core.kept_file import keep_file
from lamplighter.core.session_images import with_named_file
from lamplighter.ports import (
    AttachedFile,
    JsonObject,
    JsonValue,
    ToolResult,
    to_plain,
)
from tests.builtin_kit import tools_on
from tests.made_pdf import made_pdf


def kept(blobs: InMemoryBlobStore, data: bytes) -> AttachedFile:
    found = asyncio.run(keep_file(FakePdfReader(), blobs, "tea.pdf", data))
    assert isinstance(found, AttachedFile), found
    return found


def looked(
    work: Path, blobs: InMemoryBlobStore, page: int, file: JsonValue
) -> ToolResult:
    tools = tools_on(work.resolve(), blobs=blobs)
    arguments: JsonObject = {"file": 1, "page": page, "kept": file}
    found = asyncio.run(tools.call("look_at_page", arguments))
    assert isinstance(found, ToolResult), found
    return found


def test_a_page_comes_as_an_image_that_can_be_looked_at_closer(tmp_path: Path) -> None:
    blobs = InMemoryBlobStore(1_000_000)
    file = kept(blobs, made_pdf("Green tea", "Black tea"))
    found = looked(tmp_path, blobs, 2, to_plain(file))
    assert (found.text, found.is_error) == ("Page 2 of file 1.", False)
    (image,) = found.images
    assert (image.width, image.height) == (644, 836)
    assert image.handle.sha256 in blobs.by_hash and image.original is not None


@pytest.mark.parametrize(
    ("page", "data", "says"),
    [
        (1, None, "There is no file 1 in this chat."),
        (3, made_pdf("Green tea", "Black tea"), "File 1 has pages 1 to 2."),
        (1, b"Green tea", "File 1 is a text file, which has no pages."),
    ],
)
def test_what_can_t_be_shown_is_an_error_the_model_can_read(
    tmp_path: Path, page: int, data: bytes | None, says: str
) -> None:
    blobs = InMemoryBlobStore(1_000_000)
    file = None if data is None else to_plain(kept(blobs, data))
    found = looked(tmp_path, blobs, page, file)
    assert (found.is_error, found.text, found.images) == (True, says, ())


def test_a_file_that_is_gone_says_so(tmp_path: Path) -> None:
    blobs = InMemoryBlobStore(1_000_000)
    file = to_plain(kept(blobs, made_pdf("Green tea")))
    blobs.by_hash.clear()
    found = looked(tmp_path, blobs, 1, file)
    assert found.is_error and "Page 1 of file 1 can't be shown." in found.text


def test_a_number_finds_its_file_for_this_tool_alone() -> None:
    blobs = InMemoryBlobStore(1_000_000)
    files = [kept(blobs, made_pdf(text)) for text in ("Green tea", "Black tea")]
    asked: JsonObject = {"file": 2, "page": 1}
    assert with_named_file("look_at_page", asked, (), files) == {
        **asked,
        "kept": to_plain(files[1]),
    }
    for none in (0, 3, "2", True):
        named: JsonObject = {"file": none, "page": 1}
        assert with_named_file("look_at_page", named, (), files) == named
    # A connector's tool may have a `file` of its own.
    assert with_named_file("shop__look", asked, (), files) == asked
