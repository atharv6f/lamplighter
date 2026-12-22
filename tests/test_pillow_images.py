"""What the image program makes of each kind of image, and of a hostile one."""

# Pillow's types name numpy's, which is not installed.
# pyright: reportUnknownMemberType=false, reportUnknownArgumentType=false

import asyncio
import io
import json
import os
import signal
import struct
import subprocess
import sys
import time
import zlib
from pathlib import Path

import pytest
from PIL import Image, ImageCms, PngImagePlugin

from lamplighter.adapters.pillow_images import PillowImagePreparer, preparer
from lamplighter.ports import MOST_PREPARED_BYTES, Failure, ImageRegion, PreparedImage
from tests.made_up_images import noise, png, two_halves, written

RED, BLUE, WHITE = (255, 0, 0), (0, 0, 255), (255, 255, 255)
SRGB = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()


def ready(data: bytes) -> tuple[PreparedImage, Image.Image]:
    found = asyncio.run(PillowImagePreparer(()).prepare(data))
    assert isinstance(found, PreparedImage), found
    return found, Image.open(io.BytesIO(found.data))


def near(image: Image.Image, at: tuple[int, int], colour: tuple[int, int, int]) -> bool:
    got = image.convert("RGB").getpixel(at)
    assert isinstance(got, tuple)
    return all(abs(a - b) <= 3 for a, b in zip(got, colour, strict=True))


@pytest.mark.parametrize("form", ["PNG", "JPEG", "WEBP", "GIF"])
def test_each_format_keeps_its_pixels(form: str) -> None:
    _, image = ready(written(two_halves(400, 300), form))
    assert image.size == (400, 300)
    assert near(image, (5, 5), RED) and near(image, (395, 295), BLUE)


@pytest.mark.parametrize("form", ["GIF", "WEBP", "PNG"])
def test_an_image_that_moves_gives_its_first_frame(form: str) -> None:
    frames = [Image.new("RGB", (90, 90), colour) for colour in ("red", "blue")]
    data = written(frames[0], form, save_all=True, append_images=frames[1:])
    assert near(ready(data)[1], (45, 45), RED)


def test_a_photo_stays_a_jpeg_and_a_screenshot_a_png() -> None:
    assert ready(written(two_halves(900, 600), "JPEG"))[0].media_type == "image/jpeg"
    assert ready(png(900, 600))[0].media_type == "image/png"


def test_a_png_no_png_can_hold_well_becomes_a_jpeg_small_enough() -> None:
    # Noise is the most any image of the largest size can weigh.
    found, _ = ready(written(noise(2184, 1708), "PNG", compress_level=1))
    assert found.media_type == "image/jpeg"
    assert len(found.data) <= MOST_PREPARED_BYTES


@pytest.mark.parametrize("size", [(400, 300), (4000, 3000)])
def test_a_photo_taken_sideways_is_turned_upright(size: tuple[int, int]) -> None:
    note = Image.Exif()
    note[0x0112] = 6  # Orientation: turn it a quarter to the right.
    _, image = ready(written(two_halves(*size), "JPEG", exif=note))
    assert image.height > image.width
    assert near(image, (5, 5), RED) and near(image, (5, image.height - 5), BLUE)


def test_a_part_is_of_the_photo_as_it_is_seen() -> None:
    # Upright, the red half is the upper one.
    note = Image.Exif()
    note[0x0112] = 6
    data = written(two_halves(4000, 3000), "JPEG", exif=note)
    preparer = PillowImagePreparer(())
    colours = {(0, 400): RED, (600, 1000): BLUE}
    for (top, bottom), colour in colours.items():
        region = ImageRegion(0, top, 1000, bottom)
        found = asyncio.run(preparer.prepare_part(data, region))
        assert isinstance(found, PreparedImage), found
        assert found.media_type == "image/jpeg"
        image = Image.open(io.BytesIO(found.data))
        corners = [(5, 5), (image.width - 5, image.height - 5)]
        assert all(near(image, corner, colour) for corner in corners)


def test_a_broken_camera_note_does_not_lose_the_image() -> None:
    _, image = ready(written(two_halves(400, 300), "PNG", exif=b"made-up garbage"))
    assert near(image, (5, 5), RED)


def test_see_through_parts_are_white() -> None:
    clear = Image.new("RGBA", (60, 60), (0, 0, 0, 0))
    half = Image.new("RGBA", (3000, 3000), (255, 0, 0, 128))
    palette = Image.new("P", (60, 60), 0)
    palette.putpalette([0, 0, 0] * 256)
    assert near(ready(written(clear, "PNG"))[1], (30, 30), WHITE)
    assert near(ready(written(clear, "WEBP"))[1], (30, 30), WHITE)
    assert near(ready(written(half, "PNG"))[1], (30, 30), (255, 127, 127))
    one_colour = written(palette, "PNG", transparency=0)
    assert near(ready(one_colour)[1], (30, 30), WHITE)


def test_a_16_bit_grey_keeps_its_shade() -> None:
    middle = Image.new("I;16", (60, 60), 32768)
    assert near(ready(written(middle, "PNG"))[1], (30, 30), (128, 128, 128))


def test_print_colours_become_screen_colours() -> None:
    red_ink = Image.new("CMYK", (60, 60), (0, 255, 255, 0))
    assert near(ready(written(red_ink, "JPEG"))[1], (30, 30), RED)


def swapped_profile() -> bytes:
    """Give a colour profile in which red is blue and blue is red."""
    red, blue = SRGB.index(b"rXYZ"), SRGB.index(b"bXYZ")
    out = bytearray(SRGB)
    out[red : red + 4], out[blue : blue + 4] = b"bXYZ", b"rXYZ"
    return bytes(out)


def test_an_image_s_own_colours_become_srgb() -> None:
    data = written(two_halves(400, 300), "PNG", icc_profile=swapped_profile())
    found, image = ready(data)
    assert near(image, (5, 5), BLUE) and near(image, (395, 5), RED)
    assert b"iCCP" not in found.data


def test_a_broken_colour_profile_is_left_out() -> None:
    lab = ImageCms.ImageCmsProfile(ImageCms.createProfile("LAB")).tobytes()
    for profile in (b"made-up garbage" * 20, lab):
        data = written(two_halves(400, 300), "PNG", icc_profile=profile)
        assert near(ready(data)[1], (5, 5), RED)


def test_nothing_beside_the_pixels_comes_along() -> None:
    note = Image.Exif()
    note[0x010F] = "MADE UP CAMERA"
    words = PngImagePlugin.PngInfo()
    words.add_text("Comment", "MADE UP WORDS")
    photo = written(two_halves(400, 300), "JPEG", exif=note, comment=b"MADE UP WORDS")
    picture = written(two_halves(400, 300), "PNG", pnginfo=words, exif=note)
    for data in (photo + b"MADE UP TAIL", picture + b"MADE UP TAIL"):
        assert b"MADE UP" in data
        found, image = ready(data)
        assert b"MADE UP" not in found.data
        assert "exif" not in image.info and "comment" not in image.info


def problem_of(data: bytes) -> object:
    found = asyncio.run(PillowImagePreparer(()).prepare(data))
    assert isinstance(found, Failure), found
    return found.detail["problem"]


def test_an_image_type_not_taken_is_refused() -> None:
    for form in ("TIFF", "BMP", "ICO"):
        assert problem_of(written(two_halves(64, 64), form)) == "not_an_image"


def test_words_that_unpack_to_fill_the_memory_are_refused() -> None:
    body = b"a\0\0" + zlib.compress(b"x" * 100_000_000)
    chunk = b"zTXt" + body
    bomb = struct.pack(">I", len(body)) + chunk + struct.pack(">I", zlib.crc32(chunk))
    data = png(60, 60)
    # After the signature and the header's chunk.
    assert problem_of(data[:33] + bomb + data[33:]) == "damaged"


def stand_in(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, code: str) -> None:
    """Put a made-up program where the image program is."""
    program = tmp_path / "stand_in.py"
    program.write_text(f"import os, signal, sys, time\n{code}\n")
    monkeypatch.setattr(preparer, "CHILD", program)


@pytest.mark.parametrize(
    ("code", "kind", "problem"),
    [
        # As the real program ends itself, and as a decoder's crash ends it.
        ("os.kill(os.getpid(), signal.SIGALRM)", "invalid_input", "too_slow"),
        ("os.kill(os.getpid(), signal.SIGSEGV)", "invalid_input", "damaged"),
        ("os.kill(os.getpid(), signal.SIGKILL)", "unavailable", "program_failed"),
        ("sys.exit('made up')", "unavailable", "program_failed"),
        ("print('no header')", "unavailable", "program_failed"),
        ("print('[' * 1_000_000)", "unavailable", "program_failed"),
        ("sys.exit('made up ' * 100_000)", "unavailable", "program_failed"),
        ('print(\'{"problem": "made_up"}\')', "unavailable", "program_failed"),
        ('print(\'{"width": 50, "height": 50}\')', "unavailable", "program_failed"),
        (
            "sys.stdout.buffer.write("
            'b\'{"width": 9000, "height": 50}\\n\\xff\\xd8\\xff\')',
            "unavailable",
            "program_failed",
        ),
    ],
)
def test_a_program_that_fails_or_lies_gives_no_image(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, code: str, kind: str, problem: str
) -> None:
    stand_in(tmp_path, monkeypatch, code)
    found = asyncio.run(PillowImagePreparer(()).prepare(png(50, 50)))
    assert isinstance(found, Failure), found
    assert (found.kind, found.detail["problem"]) == (kind, problem)
    # What the program says ends up in the log, so it is kept short.
    assert len(str(found.detail)) < 300


def test_a_program_that_writes_without_end_is_stopped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stand_in(
        tmp_path, monkeypatch, "while True: sys.stdout.buffer.write(b'x' * 1_000_000)"
    )
    found = asyncio.run(PillowImagePreparer(()).prepare(png(50, 50)))
    assert isinstance(found, Failure)
    assert found.kind == "unavailable" and "wrote more than" in found.message


def test_a_cancelled_call_leaves_no_program_running(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    started = tmp_path / "pid"
    stand_in(
        tmp_path,
        monkeypatch,
        f"open({str(started)!r}, 'w').write(str(os.getpid())); time.sleep(60)",
    )

    async def cancelled() -> int:
        call = asyncio.ensure_future(PillowImagePreparer(()).prepare(png(50, 50)))
        while not (started.exists() and started.read_text()):
            await asyncio.sleep(0.01)
        call.cancel()
        with pytest.raises(asyncio.CancelledError):
            await call
        return int(started.read_text())

    with pytest.raises(ProcessLookupError):
        os.kill(asyncio.run(cancelled()), 0)


def test_the_program_ends_itself_when_its_time_is_up() -> None:
    limits = {"seconds": 1, "pixels": 100, "side": 9, "squares": 9, "square": 1}
    real = Path(preparer.__file__).with_name("child.py")
    began = time.monotonic()
    # Its input never ends, as a decoder that never does.
    with subprocess.Popen(
        [sys.executable, "-I", str(real), json.dumps(limits)], stdin=subprocess.PIPE
    ) as program:
        assert program.wait(timeout=20) == -signal.SIGALRM
    assert time.monotonic() - began < 15


def test_the_program_gets_nothing_of_the_service_s_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MADE_UP_KEY", "made up")
    stand_in(tmp_path, monkeypatch, "sys.exit(' '.join(os.environ))")
    found = asyncio.run(PillowImagePreparer(()).prepare(png(50, 50)))
    assert isinstance(found, Failure)
    assert "MADE_UP_KEY" not in str(found.detail["reason"])
