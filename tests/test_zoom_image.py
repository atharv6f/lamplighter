"""The closer look at a part of an image: its tool, and how its number finds a file."""

import asyncio
from functools import partial
from pathlib import Path
from typing import Any

import pytest

from lamplighter.adapters import FakeImagePreparer
from lamplighter.adapters.in_memory import InMemoryBlobStore
from lamplighter.core.kept_image import ORIGINAL, keep_image, keep_image_part
from lamplighter.core.session_images import with_named_file
from lamplighter.ports import (
    BlobHandle,
    Failure,
    ImagePart,
    ImageRegion,
    JsonObject,
    ToolResult,
    to_plain,
)
from tests.builtin_kit import tools_on
from tests.made_up_images import png

LEFT_TOP: JsonObject = {"image": 1, "left": 0, "top": 0, "right": 250, "bottom": 500}


def kept(blobs: InMemoryBlobStore, data: bytes) -> ImagePart:
    found = asyncio.run(keep_image(FakeImagePreparer(), blobs, data))
    assert isinstance(found, ImagePart), found
    return found


def zoomed(work: Path, blobs: InMemoryBlobStore, arguments: JsonObject) -> ToolResult:
    tools = tools_on(work.resolve(), blobs=blobs)
    found = asyncio.run(tools.call("zoom_image", arguments))
    assert isinstance(found, ToolResult), found
    return found


def test_a_shrunk_image_keeps_its_original_and_any_other_does_not() -> None:
    blobs = InMemoryBlobStore(1_000_000)
    large, small = png(5_152, 2_800), png(640, 480)
    shrunk = kept(blobs, large)
    assert shrunk.original is not None and shrunk.original.media_type == ORIGINAL
    assert blobs.by_hash[shrunk.original.sha256] == large
    assert kept(blobs, small).original is None


def test_an_original_the_store_will_not_hold_leaves_the_image_as_good() -> None:
    class Small(InMemoryBlobStore):
        async def put(self, data: bytes, media_type: str) -> BlobHandle | Failure:
            if media_type == ORIGINAL:
                return Failure("invalid_input", "none", "Too large.", "test")
            return await super().put(data, media_type)

    assert kept(Small(1_000_000), png(5_152, 2_800)).original is None


def test_a_part_is_cut_from_the_original_and_kept(tmp_path: Path) -> None:
    blobs = InMemoryBlobStore(1_000_000)
    whole = kept(blobs, png(7_600, 4_000))
    corner = {**LEFT_TOP, "right": 100, "bottom": 100, "kept": to_plain(whole)}
    found = zoomed(tmp_path, blobs, corner)
    assert found.text == "Part of image 1: 0 to 100 across, 0 to 100 down."
    (part,) = found.images
    # Twice a tenth of the original's sides. The shrunk image has a third of
    # them, so a part of that one would be smaller.
    assert (part.width, part.height) == (1_520, 800)
    assert part.handle.sha256 in blobs.by_hash


def test_a_part_of_an_image_that_was_not_shrunk_comes_from_the_image(
    tmp_path: Path,
) -> None:
    blobs = InMemoryBlobStore(1_000_000)
    whole = kept(blobs, png(640, 480))
    found = zoomed(tmp_path, blobs, {**LEFT_TOP, "kept": to_plain(whole)})
    (part,) = found.images
    assert (part.width, part.height) == (320, 480)


@pytest.mark.parametrize(
    ("change", "says"),
    [
        ({"left": 250}, "left before right"),
        ({"top": 600}, "top before bottom"),
        ({"kept": None}, "There is no image 1 in this chat."),
    ],
)
def test_a_part_that_is_none_is_an_error_the_model_can_read(
    tmp_path: Path, change: Any, says: str
) -> None:
    blobs = InMemoryBlobStore(1_000_000)
    given = {**LEFT_TOP, "kept": to_plain(kept(blobs, png(640, 480))), **change}
    found = zoomed(tmp_path, blobs, given)
    assert found.is_error and says in found.text and found.images == ()


def test_with_no_model_that_sees_there_is_no_closer_look(tmp_path: Path) -> None:
    def names(sees: bool) -> set[str]:
        tools = tools_on(tmp_path.resolve(), sees=sees)
        return {entry.spec.name for entry in tools.list_tools()}

    assert names(True) - names(False) == {"zoom_image", "look_at_page"}


def test_read_file_says_it_reads_images_only_when_a_model_sees_them(
    tmp_path: Path,
) -> None:
    def said(sees: bool) -> str:
        entries = tools_on(tmp_path.resolve(), sees=sees).list_tools()
        (found,) = [entry for entry in entries if entry.spec.name == "read_file"]
        return found.spec.description

    assert "or an image in the work folder" in said(True)
    assert "image" not in said(False)


def test_an_image_whose_file_is_gone_says_so(tmp_path: Path) -> None:
    blobs = InMemoryBlobStore(1_000_000)
    whole = kept(blobs, png(640, 480))
    blobs.by_hash.clear()
    found = zoomed(tmp_path, blobs, {**LEFT_TOP, "kept": to_plain(whole)})
    assert found.is_error and "Image 1 can't be opened again." in found.text


def test_keeping_a_part_passes_on_why_it_could_not_be_made() -> None:
    class Broken(FakeImagePreparer):
        async def prepare_part(self, data: bytes, region: ImageRegion) -> Failure:
            del data, region
            return Failure("unavailable", "none", "Made-up.", "test")

    blobs = InMemoryBlobStore(1_000_000)
    keep = partial(keep_image_part, Broken(), blobs)
    found = asyncio.run(keep(kept(blobs, png(40, 40)), ImageRegion(0, 0, 9, 9)))
    assert isinstance(found, Failure) and found.message == "Made-up."


def test_a_number_finds_its_image_for_the_zoom_alone() -> None:
    images = [ImagePart(BlobHandle(n * 64, 9, "image/png"), 40, 30) for n in "ab"]
    asked: JsonObject = {"image": 2}
    assert with_named_file("zoom_image", asked, images, ()) == {
        "image": 2,
        "kept": to_plain(images[1]),
    }
    assert with_named_file("zoom_image", {"image": 3}, images, ()) == {"image": 3}
    assert with_named_file("zoom_image", {"image": 0}, images, ()) == {"image": 0}
    # A connector's tool may have an `image` of its own.
    assert with_named_file("shop__look", asked, images, ()) == asked
