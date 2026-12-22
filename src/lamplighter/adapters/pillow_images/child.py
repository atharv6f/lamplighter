"""The program that opens an image from outside and writes it new.

It is run by its path, never imported by the harness, so a hole in an image
decoder is a hole in this short-lived program and not in the service. The
image comes on standard input. The first line of the output is JSON: the new
image's size, with its bytes after that line, or the `problem` that means there
is no image. It imports Pillow and nothing of the harness, whose ports alone
take ten times as long to import as Pillow.
"""

# Pillow's types name numpy's, which is not installed, so pyright cannot tell
# what some of its calls take. What they give back it knows.
# pyright: reportUnknownMemberType=false, reportUnknownArgumentType=false

import io
import json
import signal
import sys
import warnings
from dataclasses import dataclass
from typing import NoReturn

from PIL import Image, ImageCms, ImageOps

_FORMATS = ("PNG", "JPEG", "WEBP", "GIF")
# Above this a PNG is a photo or close to one, where a JPEG of the same look is
# less than half the size. Text and lines stay a PNG, which loses nothing.
_MOST_PNG_BYTES = 1_500_000
_PNG_LEVEL = 3
_JPEG_QUALITY = 90


@dataclass(frozen=True)
class Limits:
    """What the parent allows: the seconds it may take, and the port's sizes."""

    seconds: int
    pixels: int
    side: int
    squares: int
    square: int


@dataclass(frozen=True)
class Region:
    """A part of the upright image, in thousandths, and how much larger to make it."""

    left: int
    top: int
    right: int
    bottom: int
    most_enlarged: int


def refuse(problem: str) -> NoReturn:
    """Say why there is no image, and end."""
    print(json.dumps({"problem": problem}))
    sys.exit()


def fitted(
    width: int, height: int, most_enlarged: int, limits: Limits
) -> tuple[int, int]:
    """Give the largest size of the same shape within the limits.

    It is never more than `most_enlarged` times the size given.
    """

    def at(longest: int) -> tuple[int, int]:
        scale = longest / max(width, height)
        return max(1, round(width * scale)), max(1, round(height * scale))

    def fits(size: tuple[int, int]) -> bool:
        across, down = (-(-side // limits.square) for side in size)
        return across * down <= limits.squares

    # The squares are whole, so no formula gives the size exactly. A larger
    # longest side never needs fewer squares, so halving the range finds it.
    low, high = 1, min(max(width, height) * most_enlarged, limits.side)
    while low < high:
        middle = (low + high + 1) // 2
        low, high = (middle, high) if fits(at(middle)) else (low, middle - 1)
    return at(low)


def in_plain_mode(image: Image.Image) -> Image.Image:
    """Give the pixels in a form that shrinks well: RGB, with alpha, or CMYK."""
    if image.mode.startswith("I;16"):
        # Pillow cuts 16-bit greys off at 255, which turns most of them white.
        # The rare one that names a grey as see through keeps that grey.
        image = image.point(lambda value: value / 256).convert("L")
    see_through = image.has_transparency_data
    if image.mode in (("RGBA",) if see_through else ("RGB", "CMYK")):
        # Converting to the same form would hold a large image twice.
        return image
    return image.convert("RGBA" if see_through else "RGB")


def turned_upright(image: Image.Image) -> Image.Image:
    """Turn a photo the way its camera's note says is up."""
    try:
        return ImageOps.exif_transpose(image)
    except Exception:
        # The note is in a format of its own, which a program that edits the
        # photo can break. The pixels are still good.
        return image


def in_srgb(image: Image.Image, profile: bytes | None) -> Image.Image:
    """Give the image in sRGB, by its own colour profile when it has a good one."""
    if profile:
        try:
            converted = ImageCms.profileToProfile(
                image,
                ImageCms.ImageCmsProfile(io.BytesIO(profile)),
                ImageCms.createProfile("sRGB"),
                outputMode="RGB",
            )
        except (ImageCms.PyCMSError, OSError):
            # A broken profile is common and says nothing about the pixels,
            # which browsers then show as they are.
            converted = None
        if converted is not None:
            return converted
    return image.convert("RGB")


def on_white(image: Image.Image, least_side: int) -> Image.Image:
    """Lay the image on a new white one, so nothing but its pixels comes along."""
    size = (max(image.width, least_side), max(image.height, least_side))
    ground = Image.new("RGB", size, "white")
    ground.paste(image, mask=image if image.mode == "RGBA" else None)
    return ground


def part_of(image: Image.Image, region: Region) -> Image.Image:
    """Cut a part out of the image as it is seen, at the image's full size."""
    image.load()
    # Turned before the cut, since the part is given on the upright image.
    upright = turned_upright(image)
    width, height = upright.size
    left, top = region.left * width // 1000, region.top * height // 1000
    # Rounded up, so a part of a small image is never empty.
    right, bottom = -(-region.right * width // 1000), -(-region.bottom * height // 1000)
    return upright.crop((left, top, right, bottom))


def prepared(image: Image.Image, most_enlarged: int, limits: Limits) -> Image.Image:
    """Unpack the image, then size it, turn it upright and set its colours."""
    profile = image.info.get("icc_profile")
    image.load()
    # Upright comes after the shrink and before the profile, since turning a
    # large photo costs more, and `resize` keeps the note that says which way
    # is up.
    size = fitted(*image.size, most_enlarged, limits)
    plain = in_plain_mode(image)
    small = (
        plain if plain.size == size else plain.resize(size, Image.Resampling.LANCZOS)
    )
    upright = turned_upright(small)
    if upright.mode == "RGBA":
        # White is the same white in every RGB profile, so it can go in first.
        upright = on_white(upright, 1)
    return on_white(in_srgb(upright, profile), limits.square)


def as_jpeg(image: Image.Image) -> bytes:
    """Write the image as a JPEG that keeps thin coloured text readable."""
    out = io.BytesIO()
    # Subsampling would keep a quarter of the colour, and blur such text.
    image.save(out, "JPEG", quality=_JPEG_QUALITY, subsampling=0)
    return out.getvalue()


def as_png_if_small(image: Image.Image) -> bytes:
    """Write the image as a PNG, or as a JPEG when it turns out to be a photo."""
    out = io.BytesIO()
    image.save(out, "PNG", compress_level=_PNG_LEVEL)
    return out.getvalue() if out.tell() <= _MOST_PNG_BYTES else as_jpeg(image)


def main() -> None:
    """Prepare the image on standard input."""
    limits = Limits(**json.loads(sys.argv[1]))
    region = Region(**json.loads(sys.argv[2])) if len(sys.argv) > 2 else None
    # Ends the program even inside a decoder, so an image made to take forever
    # is told from a program that never ran.
    signal.alarm(limits.seconds)
    # Pillow checks the size against this as it opens the file, before it
    # unpacks a pixel, and warns. The warning is made an error here.
    Image.MAX_IMAGE_PIXELS = limits.pixels
    warnings.simplefilter("error", Image.DecompressionBombWarning)
    data = sys.stdin.buffer.read()
    try:
        image = Image.open(io.BytesIO(data), formats=_FORMATS)
        # A cut part no longer says which format it came from. A phone's JPEG
        # with a second picture inside calls itself MPO.
        was_jpeg = image.format in ("JPEG", "MPO")
        if region is not None:
            image = part_of(image, region)
        before = image.size
        ready = prepared(image, region.most_enlarged if region else 1, limits)
    except (Image.DecompressionBombWarning, Image.DecompressionBombError):
        refuse("too_many_pixels")
    except Image.UnidentifiedImageError:
        refuse("not_an_image")
    except Exception:
        # Pillow raises a dozen kinds of error over damaged bytes, and lists
        # none of them. Whatever it was, this image cannot be had.
        refuse("damaged")
    # A PNG of a JPEG would keep the JPEG's marks and lose its size.
    out = as_jpeg(ready) if was_jpeg else as_png_if_small(ready)
    # Compared by the longer side, since a photo may have been turned.
    shrunk = max(before) > max(ready.size)
    header = {"width": ready.width, "height": ready.height, "shrunk": shrunk}
    sys.stdout.buffer.write(json.dumps(header).encode("ascii") + b"\n" + out)


if __name__ == "__main__":
    main()
