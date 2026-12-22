"""A program of its own that turns the PDF on its input into text, as JSON.

`pdf_text.py` starts it. A PDF from a stranger can be made to keep any
reader busy for ever, and a thread cannot be stopped, so this runs in a
process that can. It imports nothing of the harness, to start quickly.
"""

import io
import json
import re
import sys

from pypdf import PageObject, PdfReader

_BLANK_LINES = re.compile(r"\n\s*\n+")


def main() -> None:
    """Write the title, the text, and whether the text was cut at `argv[1]` characters.

    A file that is no PDF, or needs a password, raises: the exit code says so.
    """
    most = int(sys.argv[1])
    reader = PdfReader(io.BytesIO(sys.stdin.buffer.read()))
    pages: list[str] = []
    room = most
    for number, page in enumerate(reader.pages, start=1):
        if room <= 0:
            break
        text = _page_text(page)
        if text:
            pages.append(f"[Page {number}]\n{text}")
            room -= len(pages[-1])
    title = reader.metadata.title if reader.metadata else None
    # Half a character, which a broken font table can give, fits in no log.
    whole = "\n\n".join(pages).encode(errors="replace").decode()
    print(
        json.dumps(
            {"title": title or "", "text": whole[:most], "cut": len(whole) > most}
        )
    )


def _page_text(page: PageObject) -> str:
    try:
        text = page.extract_text()
    except Exception as error:
        # The library raises errors of many kinds for one broken page, and the
        # other pages are still worth reading. The text says what is missing.
        return f"[This page could not be read: {type(error).__name__}.]"
    return _BLANK_LINES.sub("\n\n", text).strip()


if __name__ == "__main__":
    main()
