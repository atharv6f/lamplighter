"""Small PDFs made by hand, so a test knows every word in them."""

from collections.abc import Sequence

# A grey square, as a scan is: something drawn, and no text.
SCAN = "0.5 g 100 100 300 500 re f"


def words(text: str) -> str:
    """Give the drawing of one line of text."""
    return f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET"


def made_pdf(*pages: str, title: str = "") -> bytes:
    """Give a PDF with one line of text on each page, or an empty page for ""."""
    return drawn_pdf(*(words(text) if text else "" for text in pages), title=title)


def drawn_pdf(
    *pages: str, title: str = "", box: str = "0 0 612 792", font: str = ""
) -> bytes:
    """Give a PDF whose pages are drawn by these commands, in the PDF's own language.

    `box` is the page's size in points, and `font` adds to the font's entry.
    """
    kids = " ".join(f"{4 + 2 * at} 0 R" for at in range(len(pages)))
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>",
        f"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica {font} >>",
    ]
    for at, drawn in enumerate(pages):
        objects += [
            f"<< /Type /Page /Parent 2 0 R /MediaBox [{box}] /Resources"
            f" << /Font << /F1 3 0 R >> >> /Contents {5 + 2 * at} 0 R >>",
            f"<< /Length {len(drawn)} >>\nstream\n{drawn}\nendstream",
        ]
    return pdf_of([*objects, f"<< /Title ({title}) >>"])


def filled_form(**fields: str) -> bytes:
    """Give a PDF of one page with the word Form, and these fields filled in."""
    places = range(6, 6 + len(fields))
    named = " ".join(f"{place} 0 R" for place in places)
    drawn = words("Form")
    return pdf_of(
        [
            f"<< /Type /Catalog /Pages 2 0 R /AcroForm << /Fields [{named}] /DR"
            " << /Font << /F1 3 0 R >> >> /DA (/F1 12 Tf 0 g) >> >>",
            "<< /Type /Pages /Kids [4 0 R] /Count 1 >>",
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources"
            f" << /Font << /F1 3 0 R >> >> /Contents 5 0 R /Annots [{named}] >>",
            f"<< /Length {len(drawn)} >>\nstream\n{drawn}\nendstream",
            *(
                "<< /Type /Annot /Subtype /Widget /FT /Tx /P 4 0 R /F 4"
                f" /DA (/F1 12 Tf 0 g) /T ({name}) /V ({value})"
                f" /Rect [72 {600 - 30 * at} 300 {620 - 30 * at}] >>"
                for at, (name, value) in enumerate(fields.items())
            ),
            "<< >>",
        ]
    )


def pdf_of(objects: Sequence[str]) -> bytes:
    """Give the PDF of these objects: the first its catalog, the last its notes."""
    body = "%PDF-1.4\n"
    places: list[int] = []
    for number, held in enumerate(objects, start=1):
        places.append(len(body))
        body += f"{number} 0 obj\n{held}\nendobj\n"
    table = "".join(f"{place:010} 00000 n \n" for place in places)
    count = len(objects) + 1
    return (
        f"{body}xref\n0 {count}\n0000000000 65535 f \n{table}"
        f"trailer\n<< /Size {count} /Root 1 0 R /Info {count - 1} 0 R >>\n"
        f"startxref\n{len(body)}\n%%EOF\n"
    ).encode("ascii")
