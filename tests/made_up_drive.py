"""A stand-in for Google's Drive API: made-up documents over a made-up network.

It answers the two calls the adapter makes, from Google's pages on them, read on
2026-12-28: what a file is, and a document of Google's own as a Word file.
"""

from collections.abc import Callable
from dataclasses import dataclass, field

import httpx

URL = "https://www.googleapis.com/drive/v3/files/"
WORD = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


@dataclass
class MadeUpDrive:
    """One account's Drive. `answer` serves an `httpx.MockTransport`.

    `files` holds each document's bytes and when it was changed, and `trash` the
    ids in the trash. `refuse` answers a request in place of Drive when it gives a
    response.
    """

    files: dict[str, tuple[bytes, str]] = field(
        default_factory=dict[str, tuple[bytes, str]]
    )
    trash: set[str] = field(default_factory=set[str])
    refuse: Callable[[httpx.Request], httpx.Response | None] = lambda _: None
    asked: list[httpx.Request] = field(default_factory=list[httpx.Request])

    def answer(self, request: httpx.Request) -> httpx.Response:
        """Answer as Drive does."""
        self.asked.append(request)
        refused = self.refuse(request)
        if refused is not None:
            return refused
        path = str(request.url.copy_with(query=None)).removeprefix(URL)
        name, _, way = path.partition("/")
        if name not in self.files:
            return httpx.Response(404, json={"error": {"code": 404}})
        data, changed_at = self.files[name]
        if way == "export":
            assert request.url.params["mimeType"] == WORD
            return httpx.Response(200, content=data)
        return httpx.Response(
            200, json={"modifiedTime": changed_at, "trashed": name in self.trash}
        )
