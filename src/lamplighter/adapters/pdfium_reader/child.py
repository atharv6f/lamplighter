"""The program that opens a PDF from outside, and gives its text and pictures.

It is run by its path, never imported by the harness, so a hole in the PDF
library is a hole in this short-lived program and not in the service. The PDF
comes on standard input. The first line of the output is JSON: each page's text
and the sizes of the pictures, whose bytes follow that line, or the `problem`
that means there is nothing. It imports nothing of the harness, to start quickly.
"""

# PDFium's bindings and Pillow's come without whole types.
# pyright: reportUnknownMemberType=false, reportUnknownArgumentType=false
# pyright: reportUnknownVariableType=false, reportMissingTypeStubs=false

import contextlib
import ctypes
import io
import json
import signal
import sys
import unicodedata
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any, NoReturn

import pypdfium2 as pdfium
from PIL import Image
from pypdfium2 import raw

# A scan with a stamp or a page number typed on it holds a little text. A page
# with less than this and something drawn on it is shown as a picture too.
_LITTLE_TEXT = 200
# What draws something besides text on a page: lines, images, shades and forms.
_DRAWS = (
    raw.FPDF_PAGEOBJ_PATH,
    raw.FPDF_PAGEOBJ_IMAGE,
    raw.FPDF_PAGEOBJ_SHADING,
    raw.FPDF_PAGEOBJ_FORM,
)
# Unread characters: a font that does not say which letters its shapes are
# gives these. Tabs and line ends are of the first kind too.
_NO_LETTER = ("Cc", "Cn", "Co", "Cs")
# PDFium puts this where a word is broken at the end of a line. Whether the
# hyphen belongs to the word is not known, and "2025-2026" without it is wrong.
_BROKEN_WORD = "\x02"
_MOST_PNG_BYTES = 1_500_000
_PNG_LEVEL = 3
_JPEG_QUALITY = 90


@dataclass(frozen=True)
class Limits:
    """What the parent allows: the seconds it may take, and the port's sizes."""

    seconds: int
    chars: int
    drawn: int
    side: int
    squares: int
    page_squares: int
    square: int


def refuse(problem: str) -> NoReturn:
    """Say why there is nothing, and end."""
    print(json.dumps({"problem": problem}))
    sys.exit()


def can_be_read(text: str) -> bool:
    """Say whether nearly all of a page's text is letters. Text of none is."""
    seen = [letter for letter in text if not letter.isspace()]
    unread = sum(unicodedata.category(letter) in _NO_LETTER for letter in seen)
    return unread * 5 <= len(seen)


def with_fields(text: str, page: pdfium.PdfPage, form: pdfium.PdfFormEnv | None) -> str:
    """Give the page's text, then what is filled in on it."""
    fields = () if form is None else filled_in(page, form)
    parts = (text, *(f"[Filled in: {field}]" for field in fields))
    return "\n".join(part for part in parts if part)


def cleaned(text: str) -> str:
    """Give the text with plain line ends, and nothing in it no log can hold."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\f", "\n")
    text = text.replace(_BROKEN_WORD, "-").replace("\0", "")
    # Half a character, which a broken font table can give.
    return text.encode(errors="replace").decode()


def filled_in(page: pdfium.PdfPage, form: pdfium.PdfFormEnv) -> Iterator[str]:
    """Give each field that holds something, as its name and what it holds.

    PDFium leaves these out of the page's text.
    """
    for place in range(raw.FPDFPage_GetAnnotCount(page)):
        field = raw.FPDFPage_GetAnnot(page, place)
        try:
            if raw.FPDFAnnot_GetSubtype(field) != raw.FPDF_ANNOT_WIDGET:
                continue
            value = field_text(raw.FPDFAnnot_GetFormFieldValue, form, field)
            # What a box that is not ticked holds.
            if value and value != "Off":
                name = field_text(raw.FPDFAnnot_GetFormFieldName, form, field)
                yield f"{name}: {value}"
        finally:
            raw.FPDFPage_CloseAnnot(field)


def field_text(read: Any, form: pdfium.PdfFormEnv, field: object) -> str:
    """Read one text of a field. PDFium says how long it is, then writes it."""
    length = read(form, field, None, 0)
    held = ctypes.create_string_buffer(length)
    into = ctypes.cast(held, ctypes.POINTER(raw.FPDF_WCHAR))
    read(form, field, into, length)
    return cleaned(held.raw.decode("utf-16-le", "replace")).strip()


def only_text(page: pdfium.PdfPage) -> bool:
    """Say whether nothing but text is drawn on the page, or nothing at all."""
    items = page.get_objects(max_depth=1)
    return all(raw.FPDFPageObj_GetType(item) not in _DRAWS for item in items)


def sized(page: pdfium.PdfPage, most_squares: int, limits: Limits) -> float:
    """Give the scale at which the page is as large as the limits let it be."""
    width, height = page.get_size()
    for longest in range(limits.side, limits.square, -1):
        scale = longest / max(width, height)
        # PDFium rounds each side up.
        across, down = (
            int(side * scale) // limits.square + 1 for side in (width, height)
        )
        if across * down <= most_squares:
            return scale
    return limits.square / max(width, height)


def drawn(page: pdfium.PdfPage, most_squares: int, limits: Limits) -> Image.Image:
    """Draw the page on white, each side at least one square long."""
    # The bindings name a whole number here, and take any.
    scale: Any = sized(page, most_squares, limits)
    picture = page.render(scale=scale).to_pil()
    least = limits.square
    ground = Image.new(
        "RGB", (max(picture.width, least), max(picture.height, least)), "white"
    )
    ground.paste(picture)
    return ground


def written(picture: Image.Image) -> bytes:
    """Write the picture as a PNG, or as a JPEG when it is a photo or a scan."""
    out = io.BytesIO()
    picture.save(out, "PNG", compress_level=_PNG_LEVEL)
    if out.tell() > _MOST_PNG_BYTES:
        out = io.BytesIO()
        picture.save(out, "JPEG", quality=_JPEG_QUALITY, subsampling=0)
    return out.getvalue()


class Found:
    """What the program gives back: texts, the pictures' sizes, and their bytes."""

    def __init__(self) -> None:
        """Hold nothing yet."""
        self.texts: list[str] = []
        self.pictures: list[dict[str, object]] = []
        self.bodies: list[bytes] = []

    def add(self, number: int, page: pdfium.PdfPage, limits: Limits) -> None:
        """Draw the page for a model to look at, then as large as an image may be."""
        sizes: list[dict[str, int]] = []
        bodies: list[bytes] = []
        for squares in (limits.page_squares, limits.squares):
            picture = drawn(page, squares, limits)
            data = written(picture)
            bodies.append(data)
            sizes.append(
                {"width": picture.width, "height": picture.height, "bytes": len(data)}
            )
        # Together, so a page that breaks at its second picture leaves nothing.
        self.bodies.extend(bodies)
        self.pictures.append({"page": number, "sizes": sizes})


def read_all(document: pdfium.PdfDocument, limits: Limits) -> Found:
    """Give every page's text, and pictures of the first pages that need one."""
    found = Found()
    left = limits.chars
    for number in range(1, len(document) + 1):
        text = ""
        # A broken page gives what was read of it, and the others are still
        # worth reading.
        with contextlib.suppress(pdfium.PdfiumError):
            page = document[number - 1]
            letters = cleaned(page.get_textpage().get_text_bounded()).strip()
            readable = can_be_read(letters)
            text = with_fields(letters if readable else "", page, document.formenv)
            if (
                len(found.pictures) < limits.drawn
                and len(text) < _LITTLE_TEXT
                and not (readable and only_text(page))
            ):
                found.add(number, page, limits)
            page.close()
        left -= len(text)
        if left < 0:
            refuse("too_much_text")
        found.texts.append(text)
    return found


def draw_one(document: pdfium.PdfDocument, number: int, limits: Limits) -> Found:
    """Give a picture of one page."""
    if not 1 <= number <= len(document):
        refuse("no_such_page")
    found = Found()
    try:
        found.add(number, document[number - 1], limits)
    except pdfium.PdfiumError:
        refuse("damaged")
    return found


def main() -> None:
    """Read the PDF on standard input, or draw the one page `argv[2]` names."""
    limits = Limits(**json.loads(sys.argv[1]))
    # Ends the program even inside PDFium, so a PDF made to take forever is
    # told from a program that never ran.
    signal.alarm(limits.seconds)
    try:
        document = pdfium.PdfDocument(sys.stdin.buffer.read())
    except pdfium.PdfiumError as error:
        locked = error.err_code == raw.FPDF_ERR_PASSWORD
        refuse("locked" if locked else "not_a_pdf")
    # Without this a filled in form is drawn, and read, as an empty one.
    document.init_forms()
    if len(sys.argv) > 2:
        found = draw_one(document, int(sys.argv[2]), limits)
    else:
        found = read_all(document, limits)
    header = {"texts": found.texts, "pictures": found.pictures}
    line = json.dumps(header).encode("ascii")
    sys.stdout.buffer.write(b"".join((line, b"\n", *found.bodies)))


if __name__ == "__main__":
    main()
