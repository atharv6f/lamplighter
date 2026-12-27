"""Made-up skills, and a made-up web that serves them, for tests of adding one."""

import hashlib
import io
import json
import socket
import zipfile
from collections.abc import Mapping

import httpx

from lamplighter.adapters import SkillLinks
from lamplighter.ports import SkillFolder, SourceFile

SKILL_TEXT = """---
name: Meeting Notes
description: Turns notes of a meeting into what was decided.
author: Lena Park
---
List the decisions first. The shape is in shape.md.
"""
SHAPE_TEXT = "Decided, then who does what.\n"
MADE_UP_SKILL = SkillFolder(
    "github.com/made-up/skills/meeting-notes",
    (
        SourceFile("SKILL.md", SKILL_TEXT),
        SourceFile("references/shape.md", SHAPE_TEXT),
        SourceFile("run.py", None),
    ),
)
PUBLIC, PRIVATE = "93.184.215.14", "192.168.1.10"


def git_hash(data: bytes) -> str:
    """Give the hash git names a file's contents by."""
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def zipped(files: Mapping[str, str]) -> bytes:
    """Give a zip that holds these files."""
    held = io.BytesIO()
    with zipfile.ZipFile(held, "w", zipfile.ZIP_DEFLATED) as packed:
        for path, text in files.items():
            packed.writestr(path, text)
    return held.getvalue()


class MadeUpWeb:
    """Sites that answer from a table, and a look-up that gives each an address.

    `pages` holds an answer for each address, with no query. `addresses` gives
    a host another address than the public one, and `asked` keeps each request
    as the address it connected to and the page it named.
    """

    def __init__(
        self,
        pages: Mapping[str, httpx.Response],
        addresses: Mapping[str, str] | None = None,
    ) -> None:
        """Serve these pages, and answer 404 to any other."""
        self.pages = dict(pages)
        self._addresses = addresses or {}
        self.asked: list[tuple[str, str]] = []

    async def resolve(self, host: str, port: int) -> tuple[str, ...]:
        """Give the host's address, or fail for a host no page is on."""
        del port
        known = any(httpx.URL(page).host == host for page in self.pages)
        if not known and host not in self._addresses:
            raise socket.gaierror(socket.EAI_NONAME, host)
        return (self._addresses.get(host, PUBLIC),)

    def transport(self) -> httpx.AsyncBaseTransport:
        """Give a transport that answers from the table."""
        return httpx.MockTransport(self._answer)

    def _answer(self, request: httpx.Request) -> httpx.Response:
        page = f"https://{request.headers['host']}{request.url.path}"
        self.asked.append((request.url.host, page))
        held = self.pages.get(page, httpx.Response(404))
        # Streamed, as an answer off the network is.
        stream = httpx.ByteStream(held.content)
        return httpx.Response(held.status_code, headers=held.headers, stream=stream)

    def links(self) -> SkillLinks:
        """Give what reads a skill from this web."""
        return SkillLinks(self.resolve, self.transport)


def github(files: Mapping[str, str], repo: str = "made-up/skills") -> MadeUpWeb:
    """Give a web whose GitHub has one repository with these files on `HEAD`."""
    raw = f"https://raw.githubusercontent.com/{repo}/HEAD"
    tree = [
        {
            "path": path,
            "mode": "100644",
            "type": "blob",
            "sha": git_hash(text.encode()),
        }
        for path, text in files.items()
    ]
    pages = {
        f"{raw}/{path}": httpx.Response(200, content=text.encode())
        for path, text in files.items()
    }
    listed = json.dumps({"tree": tree, "truncated": False})
    pages[f"https://api.github.com/repos/{repo}/git/trees/HEAD"] = httpx.Response(
        200, content=listed.encode()
    )
    return MadeUpWeb(pages)
