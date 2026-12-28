"""The tool that puts a copy of a file in Google Drive, beside Google's own.

Google's server takes a file's bytes inside the call. A call here names the file
instead, as it is kept on this Mac, so what you are asked about is short, and the
bytes are added on the way out.
"""

import base64
from collections.abc import Mapping
from typing import Any

import httpx

from lamplighter.adapters.extra_tools import ServerCall
from lamplighter.adapters.mcp_wire import SessionFailure
from lamplighter.ports import HANDED_FILE_SCHEMA, BlobStore, Failure, handed_file

SAVE_COPY = "google_api/save_copy"
# Google's own tool, which makes a file and answers with it.
_CREATE = "create_file"

_NOT_KEPT = "The file to send isn't on this Mac any more. Nothing was sent."
_SAVE_COPY_TOOL: dict[str, Any] = {
    "name": SAVE_COPY,
    "description": (
        "Put a copy of a file in Google Drive. A Word file becomes a Google Doc,"
        " an Excel file a Google Sheet and a PowerPoint file Google Slides."
    ),
    "inputSchema": {
        "type": "object",
        "properties": {
            "title": {"type": "string", "minLength": 1},
            "file": HANDED_FILE_SCHEMA,
        },
        "required": ["title", "file"],
        "additionalProperties": False,
    },
}


class DriveTools:
    """Puts a copy of a file in Google Drive. Satisfies ExtraTools."""

    def __init__(self, blobs: BlobStore) -> None:
        """Read the files from `blobs`."""
        self._blobs = blobs

    def listed(self) -> list[dict[str, Any]]:
        """Give the one tool."""
        return [_SAVE_COPY_TOOL]

    async def call(
        self, http: httpx.AsyncClient, name: str, arguments: Mapping[str, Any]
    ) -> dict[str, Any] | SessionFailure | ServerCall:
        """Give the call of Google's own tool that sends the file."""
        del http, name
        data = await sent_bytes(self._blobs, arguments["file"])
        if isinstance(data, SessionFailure):
            return data
        # With no word against it, Google turns a file of Word, Excel or
        # PowerPoint into one of its own that can be edited there.
        return ServerCall(
            _CREATE,
            {
                "title": arguments["title"],
                "contentMimeType": arguments["file"]["media_type"],
                "base64Content": base64.b64encode(data).decode("ascii"),
            },
        )


async def sent_bytes(
    blobs: BlobStore, argument: Mapping[str, Any]
) -> bytes | SessionFailure:
    """Give the bytes of the file a call names, or why nothing is sent."""
    file = handed_file(argument)
    data = None if file is None else await blobs.get(file.file)
    if data is None or isinstance(data, Failure):
        return SessionFailure("left_alone", _NOT_KEPT)
    return data
