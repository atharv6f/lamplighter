"""Makes one web page file of a page, with its rows in it, for any browser.

The app shows a page behind walls that a browser doesn't have. So the file
brings its own: the page runs in a frame that may run its script and nothing
else, and a policy in front of it blocks every address. Tried in Chromium, 21
ways out of a page were all closed by it. One stayed open that no file can
close: a frame inside the page can still make a direct connection, as a video
call does. The file goes nowhere by itself, only where you put it.
"""

import json
from dataclasses import dataclass
from datetime import date
from html import escape

from lamplighter.core.page_rows import may_hold_rows, rows_told, sheet_named
from lamplighter.core.sheet import read_sheet
from lamplighter.ports import (
    ArtifactAt,
    ArtifactLibrary,
    Failure,
    JsonValue,
    SheetCalculator,
)

# The frame's own policy blocks what the page loads. The one round it says the
# same, and blocks the frame from going to an address, which carries words out
# as well as a picture does.
_POLICY = (
    "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline';"
    " img-src data:; font-src data:; form-action 'none'; base-uri 'none'"
)

_FILE = """\
<!doctype html>
<html>
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="{policy}">
<meta name="referrer" content="no-referrer">
<meta name="viewport" content="width=device-width">
<title>{title}</title>
<style>html, body {{ margin: 0; height: 100% }}
iframe {{ display: block; border: 0; width: 100%; height: 100% }}</style>
</head>
<body><iframe title="{title}" sandbox="allow-scripts" srcdoc="{page}"></iframe></body>
</html>
"""

_PAGE = (
    '<!doctype html><meta charset="utf-8">'
    '<meta http-equiv="Content-Security-Policy" content="{policy}">'
    "<script>{script}</script>{html}"
)

# What the page finds in place of the app. It gives a new copy each time, as
# the app does, so a page that changes what it got finds the rows as they were.
_SCRIPT = """\
(() => {
  const rows = %s
  const saved = async () => {
    throw new Error('This is a saved copy, so it keeps nothing.')
  }
  const lamplighter = Object.freeze({
    rows: async table => {
      if (!Object.hasOwn(rows, table)) throw new Error('There is no such table.')
      return structuredClone(rows[table])
    },
    save: saved, add: saved, remove: saved, onChange: () => {},
  })
  const found = { value: lamplighter, configurable: true }
  Object.defineProperty(window, 'lamplighter', found)
  for (const name of ['RTCPeerConnection', 'webkitRTCPeerConnection', 'WebTransport']) {
    Object.defineProperty(window, name, { value: undefined })
  }
})()"""


@dataclass(frozen=True)
class PageFiles:
    """Makes the web page file of a page."""

    library: ArtifactLibrary
    calculator: SheetCalculator

    async def web_page(self, at: ArtifactAt, today: date) -> bytes | Failure:
        """Make the file, with the rows as they are now."""
        rows = await self._rows(at, today)
        if isinstance(rows, Failure):
            return rows
        # A `<` in a row could end the script it stands in.
        told = json.dumps(rows, ensure_ascii=False).replace("<", "\\u003c")
        html = "".join(str(part.body.get("html", "")) for part in at.parts)
        page = _PAGE.format(policy=_POLICY, script=_SCRIPT % told, html=html)
        return _FILE.format(
            policy=_POLICY, title=escape(at.head.title), page=escape(page)
        ).encode("utf-8")

    async def _rows(
        self, at: ArtifactAt, today: date
    ) -> dict[str, JsonValue] | Failure:
        named = sheet_named(at.parts)
        sheet = None if named is None else await self.library.get(named)
        if isinstance(sheet, Failure):
            return sheet
        if sheet is None or not may_hold_rows(at.head, sheet.head):
            return {}
        return await rows_told(self.calculator, read_sheet(sheet.parts), today)
