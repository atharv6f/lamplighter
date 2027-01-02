"""Makes one web page file of a page, with its rows in it, for any browser.

The app shows a page behind walls that a browser doesn't have. So the file
brings its own: the page runs in a frame that may run its script and nothing
else, and a policy in front of it blocks what it loads. No policy blocks a
direct connection, as a video call makes, so a script takes out what makes
one. It takes out every frame inside the page too, since each would bring its
own.

One way out stays open, and no file can close it: a browser looks up an address
and connects to it before it asks the policy, so a page can put a few words in
the name of an address and move there. The app says so where the file is saved.
The file goes nowhere by itself, only where you put it.
"""

import json
import re
from dataclasses import dataclass
from datetime import date
from html import escape

from lamplighter.app.link.artifact_files import StoreFailed, Zipped
from lamplighter.app.zipped_files import zipped
from lamplighter.core.artifact_tabs import held_as
from lamplighter.core.page_rows import may_hold_rows, rows_told, sheet_named
from lamplighter.core.sheet_beside import tables_of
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
    '<meta http-equiv="Content-Security-Policy" content="{policy}; '
    "require-trusted-types-for 'script'; trusted-types default\">"
    "<script>{keep_in}</script><script>{script}</script>{html}"
)

# Takes out what makes a direct connection, and each frame before it loads.
# The page's script runs later and can change every function for itself, so
# those used here are held from the start. It never gets a clean window to take
# another from: that is what a frame would be. A part whose inside can't be
# looked into is watched from when it is made, and what makes one from a text
# is taken out.
_KEEP_IN = """\
(() => {
  const held = given => Function.prototype.call.bind(given)
  const count = held(Object.getOwnPropertyDescriptor(NodeList.prototype, 'length').get)
  const takeOut = held(Element.prototype.remove)
  const observe = held(MutationObserver.prototype.observe)
  const attach = held(Element.prototype.attachShadow)
  const Observer = MutationObserver
  const watch = (root, find) => {
    const look = () => {
      const frames = find(root, 'iframe, frame, object, embed')
      for (let at = 0; at < count(frames); at++) takeOut(frames[at])
    }
    observe(new Observer(look), root, { childList: true, subtree: true })
  }
  watch(document, held(Document.prototype.querySelectorAll))
  const inShadow = held(DocumentFragment.prototype.querySelectorAll)
  Element.prototype.attachShadow = function (options) {
    // A copy of it would be a part that nothing watches.
    const shadow = attach(this, { ...options, clonable: false })
    watch(shadow, inShadow)
    return shadow
  }
  // A page that moves to a script's address gets a clean window in WebKit.
  // The policy has the browser ask here before each such move.
  if (window.trustedTypes) {
    trustedTypes.createPolicy('default', {
      createHTML: text => text,
      createScriptURL: text => text,
      createScript: (text, _, into) => (into === 'Location href' ? null : text),
    })
  } else {
    // An older browser can't be made to ask, so there the page runs nothing.
    const shut = document.createElement('meta')
    shut.httpEquiv = 'Content-Security-Policy'
    shut.content = "script-src 'none'"
    document.head.append(shut)
    addEventListener('DOMContentLoaded', () => {
      const why = document.createElement('p')
      why.textContent = 'This page needs a newer browser to work.'
      document.body.prepend(why)
    })
  }
  const lost = { value: undefined, configurable: false }
  // What reads a text into a page can make a part that nothing watches. The
  // two kept can't, and older pages use them.
  const kept = ['insertAdjacentHTML', 'getHTML']
  for (const owner of [Element, ShadowRoot, Document, CharacterData, DocumentType]) {
    for (const from of [owner, owner.prototype]) {
      for (const name of Object.getOwnPropertyNames(from)) {
        const reads = /HTML|unsafe/i.test(name) && !kept.includes(name)
          && typeof Object.getOwnPropertyDescriptor(from, name).value === 'function'
        if (reads) Object.defineProperty(from, name, lost)
      }
    }
  }
  for (const name of ['write', 'writeln', 'open']) {
    Object.defineProperty(Document.prototype, name, lost)
  }
  for (const name of Object.getOwnPropertyNames(window)) {
    if (/^(webkit|moz)?RTC|^WebTransport/.test(name)) {
      Object.defineProperty(window, name, lost)
    }
  }
})()"""
# Makes a part nobody can look into, straight from the page's text.
_CLOSED_PART = re.compile("shadowrootmode", re.IGNORECASE)

# What the page finds in place of the app. It gives a new copy each time, as
# the app does, so a page that changes what it got finds the rows as they were.
_SCRIPT = """\
(() => {
  const rows = %s
  const saved = async () => {
    throw new Error('This is a saved copy, so it keeps and asks nothing.')
  }
  const lamplighter = Object.freeze({
    get today() {
      const now = new Date()
      const two = number => String(number).padStart(2, '0')
      return [now.getFullYear(), two(now.getMonth() + 1), two(now.getDate())].join('-')
    },
    rows: async table => {
      if (!Object.hasOwn(rows, table)) throw new Error('There is no such table.')
      return structuredClone(rows[table])
    },
    save: saved, add: saved, remove: saved, ask: saved, act: saved,
    behind: () => {}, onChange: () => {},
  })
  const found = { value: lamplighter, configurable: true }
  Object.defineProperty(window, 'lamplighter', found)
})()"""


@dataclass(frozen=True)
class PageFiles:
    """Makes the web page file of a page."""

    library: ArtifactLibrary
    calculator: SheetCalculator

    async def web_page(
        self, at: ArtifactAt, today: date
    ) -> bytes | Zipped | StoreFailed | Failure:
        """Make the file, with the rows as they are now, or a zip of several pages."""
        files: list[bytes] = []
        pages = held_as(at, "page")
        for name, page in pages:
            made = await self._one(page, name or at.head.title, today)
            if not isinstance(made, bytes):
                return made
            files.append(made)
        if len(files) == 1:
            return files[0]
        return zipped([name for name, _ in pages], files, ".html")

    async def _one(
        self, at: ArtifactAt, title: str, today: date
    ) -> bytes | StoreFailed | Failure:
        rows = await self._rows(at, today)
        if isinstance(rows, StoreFailed | Failure):
            return rows
        # A `<` in a row could end the script it stands in.
        told = json.dumps(rows, ensure_ascii=False).replace("<", "\\u003c")
        html = "".join(str(part.body.get("html", "")) for part in at.parts)
        page = _PAGE.format(
            policy=_POLICY,
            keep_in=_KEEP_IN,
            script=_SCRIPT % told,
            html=_CLOSED_PART.sub("data-closed", html),
        )
        return _FILE.format(
            policy=_POLICY, title=escape(title), page=escape(page)
        ).encode("utf-8")

    async def _rows(
        self, at: ArtifactAt, today: date
    ) -> dict[str, JsonValue] | StoreFailed | Failure:
        named = sheet_named(at.parts)
        sheet = None if named is None else await self.library.get(named)
        if isinstance(sheet, Failure):
            return StoreFailed(sheet)
        if sheet is None or not may_hold_rows(at.head, sheet):
            return {}
        return await rows_told(self.calculator, tables_of(sheet), today)
