"""The promises of the image preparer's port, checked on the fake and the adapter."""

import asyncio
import io

import pytest
from PIL import Image

from lamplighter.adapters import FakeImagePreparer
from lamplighter.adapters.pillow_images import PillowImagePreparer
from lamplighter.ports import (
    MOST_IMAGE_BYTES,
    MOST_IMAGE_SIDE,
    MOST_IMAGE_SQUARES,
    Failure,
    ImagePreparer,
    PreparedImage,
    image_squares,
)
from tests.made_up_images import claiming_png, png


@pytest.fixture(params=["fake", "pillow"])
def preparer(request: pytest.FixtureRequest) -> ImagePreparer:
    return FakeImagePreparer() if request.param == "fake" else PillowImagePreparer(())


def ready(preparer: ImagePreparer, data: bytes) -> PreparedImage:
    found = asyncio.run(preparer.prepare(data))
    assert isinstance(found, PreparedImage), found
    return found


def refused(preparer: ImagePreparer, data: bytes) -> tuple[str, object]:
    found = asyncio.run(preparer.prepare(data))
    assert isinstance(found, Failure), found
    assert found.effect == "none"
    return found.kind, found.detail["problem"]


@pytest.mark.parametrize("size", [(28, 28), (640, 480), (2576, 1344), (1932, 1932)])
def test_an_image_that_fits_keeps_its_size(
    preparer: ImagePreparer, size: tuple[int, int]
) -> None:
    found = ready(preparer, png(*size))
    assert (found.width, found.height) == size


@pytest.mark.parametrize(
    "size", [(2577, 100), (2576, 2576), (4032, 3024), (3024, 1964), (300, 9000)]
)
def test_an_image_too_large_is_shrunk_and_keeps_its_shape(
    preparer: ImagePreparer, size: tuple[int, int]
) -> None:
    found = ready(preparer, png(*size))
    assert max(found.width, found.height) <= MOST_IMAGE_SIDE
    assert image_squares(found.width, found.height) <= MOST_IMAGE_SQUARES
    # The other side is within a pixel of where the shape puts it.
    assert abs(found.width * size[1] / size[0] - found.height) <= max(
        1, size[1] / size[0]
    )


def test_a_thin_image_gets_sides_a_model_can_see(preparer: ImagePreparer) -> None:
    dot, line = ready(preparer, png(1, 1)), ready(preparer, png(500, 3))
    assert (dot.width, dot.height) == (28, 28)
    assert (line.width, line.height) == (500, 28)


def test_the_bytes_are_an_image_of_the_format_and_size_said(
    preparer: ImagePreparer,
) -> None:
    found = ready(preparer, png(400, 300))
    opened = Image.open(io.BytesIO(found.data))
    assert opened.size == (found.width, found.height)
    assert opened.get_format_mimetype() == found.media_type


def test_the_same_bytes_give_the_same_image(preparer: ImagePreparer) -> None:
    data = png(3000, 2000)
    assert ready(preparer, data) == ready(preparer, data)


def test_bytes_that_are_no_image_are_refused(preparer: ImagePreparer) -> None:
    for data in (b"", b"made-up text", b"%PDF-1.7 made up", b"<svg></svg>"):
        assert refused(preparer, data) == ("invalid_input", "not_an_image")


def test_half_an_image_is_refused(preparer: ImagePreparer) -> None:
    data = png(900, 700)
    found = refused(preparer, data[: len(data) // 2])
    assert found == ("invalid_input", "damaged")


def test_an_image_that_unpacks_to_fill_the_memory_is_refused(
    preparer: ImagePreparer,
) -> None:
    for size in ((10_001, 10_000), (60_000, 60_000)):
        found = refused(preparer, claiming_png(*size))
        assert found == ("too_large", "too_many_pixels")


def test_a_file_too_long_is_refused(preparer: ImagePreparer) -> None:
    found = refused(preparer, b"\0" * (MOST_IMAGE_BYTES + 1))
    assert found == ("too_large", "too_many_bytes")


def test_images_at_the_same_time_each_get_their_own(preparer: ImagePreparer) -> None:
    async def all_of_them() -> list[PreparedImage | Failure]:
        sizes = range(100, 105)
        return await asyncio.gather(*(preparer.prepare(png(n, n)) for n in sizes))

    widths = [
        found.width if isinstance(found, PreparedImage) else found
        for found in asyncio.run(all_of_them())
    ]
    assert widths == [100, 101, 102, 103, 104]
