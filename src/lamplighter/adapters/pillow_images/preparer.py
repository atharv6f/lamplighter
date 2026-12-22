"""Runs the image program for each image, and checks what it gives back."""

import asyncio
import dataclasses
import json
import signal
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from lamplighter.adapters.own_process import ProcessEnd, run_own
from lamplighter.adapters.wire_json import Unreadable, parse_object, text_in, whole_in
from lamplighter.ports import (
    IMAGE_SQUARE,
    MOST_ENLARGED,
    MOST_IMAGE_BYTES,
    MOST_IMAGE_PIXELS,
    MOST_IMAGE_SIDE,
    MOST_IMAGE_SQUARES,
    MOST_PREPARED_BYTES,
    Failure,
    FailureKind,
    ImageRegion,
    PreparedImage,
    image_squares,
)

CHILD = Path(__file__).with_name("child.py")

# The program ends itself after the first, whatever a decoder is doing. The
# second is for a program that never got that far.
_IMAGE_SECONDS = 20
_PROGRAM_SECONDS = 30
# A 48 megapixel photo takes about 300 MB while it is open, and the worst image
# taken about 900 MB, so more at a time could push a local model out of memory.
_AT_A_TIME = 2
# How a decoder ends the program when an image breaks it, as it will each time.
# Any other signal came from outside, such as a Mac short of memory.
_CRASHES = {signal.SIGSEGV, signal.SIGBUS, signal.SIGABRT, signal.SIGILL, signal.SIGFPE}
# The first line holds the size or one word. A longer one is not read as
# JSON at all, since text made to nest deep enough ends the reader.
_HEADER_BYTES = 200
_REASON_CHARACTERS = 200
_SOURCE = "pillow_images"

_MESSAGES: dict[str, tuple[FailureKind, str]] = {
    "too_many_bytes": ("too_large", "The image's file is over 50 MB."),
    "too_many_pixels": ("too_large", "The image is over 100 megapixels."),
    "not_an_image": ("invalid_input", "The file isn't a PNG, JPEG, WebP or GIF image."),
    "damaged": ("invalid_input", "The image is damaged and can't be opened."),
    "too_slow": ("invalid_input", "The image took too long to open."),
}


class PillowImagePreparer:
    """Prepares each image in a program of its own. Satisfies ImagePreparer.

    `wall` is the words that go before the program's command to run it where
    it reaches no network and writes no file. The program gets nothing of this
    process's environment, so there is no key in it to take.
    """

    def __init__(self, wall: Sequence[str]) -> None:
        """Take the wall's words. An empty wall is for tests off a Mac."""
        limits = {
            "seconds": _IMAGE_SECONDS,
            "pixels": MOST_IMAGE_PIXELS,
            "side": MOST_IMAGE_SIDE,
            "squares": MOST_IMAGE_SQUARES,
            "square": IMAGE_SQUARE,
        }
        # `-I` keeps the program from importing anything from the folder it is
        # started in or from the owner's own packages.
        self._argv = [*wall, sys.executable, "-I", str(CHILD), json.dumps(limits)]
        self._turns = asyncio.Semaphore(_AT_A_TIME)

    async def prepare(self, data: bytes) -> PreparedImage | Failure:
        """Run the program on the image, and give the image it wrote."""
        return await self._run(data, ())

    async def prepare_part(
        self, data: bytes, region: ImageRegion
    ) -> PreparedImage | Failure:
        """Run the program on the image, and give the part it wrote."""
        part = {**dataclasses.asdict(region), "most_enlarged": MOST_ENLARGED}
        return await self._run(data, (json.dumps(part),))

    async def _run(self, data: bytes, part: Sequence[str]) -> PreparedImage | Failure:
        if len(data) > MOST_IMAGE_BYTES:
            return _refused("too_many_bytes")
        async with self._turns:
            ended = await run_own(
                [*self._argv, *part],
                {},
                _PROGRAM_SECONDS,
                "The image program",
                source=_SOURCE,
                stdin=data,
                # The wall may close the folder the service itself stands in.
                cwd="/",
                most_out=MOST_PREPARED_BYTES + _HEADER_BYTES,
            )
        if isinstance(ended, Failure):
            return ended
        return _read(ended)


def _read(ended: ProcessEnd) -> PreparedImage | Failure:
    """Give the image or the problem in what the program wrote."""
    if ended.code == -signal.SIGALRM:
        return _refused("too_slow")
    if -ended.code in _CRASHES:
        return _refused("damaged")
    if ended.code != 0:
        return _broken(ended.error_line())
    line, _, image = ended.out.partition(b"\n")
    if len(line) > _HEADER_BYTES:
        return _broken("a first line too long to be the size")
    try:
        header = parse_object(line.decode("utf-8", "replace"))
        if "problem" in header:
            return _refused(text_in(header, "problem"))
        return _checked(header, image)
    except (Unreadable, KeyError) as problem:
        return _broken(str(problem))


def _checked(header: dict[str, Any], image: bytes) -> PreparedImage:
    """Give the image once it holds to the port's sizes.

    The program opened bytes from outside, so what it says is not taken on
    trust: a hole in a decoder could make it say anything.
    """
    width, height = whole_in(header, "width"), whole_in(header, "height")
    sides_fit = all(IMAGE_SQUARE <= side <= MOST_IMAGE_SIDE for side in (width, height))
    if not sides_fit or image_squares(width, height) > MOST_IMAGE_SQUARES:
        raise Unreadable(f"an image of {width} by {height} pixels")
    shrunk = header["shrunk"]
    if not isinstance(shrunk, bool):
        raise Unreadable("no word on whether the image was shrunk")
    if len(image) > MOST_PREPARED_BYTES:
        raise Unreadable(f"an image of {len(image)} bytes")
    if image.startswith(b"\x89PNG\r\n\x1a\n"):
        return PreparedImage(image, "image/png", width, height, shrunk)
    if image.startswith(b"\xff\xd8\xff"):
        return PreparedImage(image, "image/jpeg", width, height, shrunk)
    raise Unreadable("bytes that are neither a PNG nor a JPEG")


def _refused(problem: str) -> Failure:
    kind, message = _MESSAGES[problem]
    return Failure(kind, "none", message, _SOURCE, detail={"problem": problem})


def _broken(reason: str) -> Failure:
    return Failure(
        "unavailable",
        "none",
        "The image couldn't be opened, because the image program failed.",
        _SOURCE,
        detail={"problem": "program_failed", "reason": reason[:_REASON_CHARACTERS]},
    )
