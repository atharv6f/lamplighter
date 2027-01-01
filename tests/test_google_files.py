"""A copy put in Google Drive goes through Google's own tool, with the file's bytes."""

import asyncio
import base64
import json
from typing import Any

import httpx
import pytest

from lamplighter.adapters.google_files import SAVE_COPY, DriveTools
from lamplighter.adapters.in_memory import InMemoryBlobStore
from lamplighter.adapters.mcp_http import HttpTransport
from lamplighter.adapters.mcp_session import McpSession
from lamplighter.adapters.mcp_wire import SessionFailure
from lamplighter.ports import BlobHandle, HandedFile

WORD = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
MADE = {"id": "f-1", "title": "Plan", "viewUrl": "https://docs.example/f-1"}


class MadeUpDrive:
    """A made-up Drive server that keeps each call it was sent."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        message = json.loads(request.content)
        if "id" not in message:
            return httpx.Response(202)
        match message["method"]:
            case "server/discover":
                result: dict[str, Any] = {
                    "supportedVersions": ["2026-07-28"],
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "made-up", "version": "1"},
                }
            case "tools/list":
                tool = {"name": "create_file", "inputSchema": {"type": "object"}}
                result = {"tools": [tool]}
            case _:
                self.calls.append(message["params"])
                result = {"content": [], "structuredContent": MADE}
        reply = {"jsonrpc": "2.0", "id": message["id"], "result": result}
        return httpx.Response(200, json=reply)


def saved(server: MadeUpDrive, blobs: InMemoryBlobStore, file: Any) -> Any:
    """Put a copy in the made-up Drive, over a session as the app opens one."""

    async def scenario() -> Any:
        transport = HttpTransport(
            "https://mcp.example.com/mcp",
            httpx.MockTransport(server),
            DriveTools(blobs),
        )
        session = McpSession(transport, "drive", "1")
        assert await session.open() is None
        await session.list_tools(5)
        got = await session.call_tool(SAVE_COPY, {"title": "Plan", "file": file}, 5)
        await session.close()
        return got

    return asyncio.run(scenario())


def kept(blobs: InMemoryBlobStore) -> BlobHandle:
    put = asyncio.run(blobs.put(b"made-up Word file", WORD))
    assert isinstance(put, BlobHandle)
    return put


def test_google_s_own_tool_is_sent_the_bytes_and_its_answer_is_the_result() -> None:
    server, blobs = MadeUpDrive(), InMemoryBlobStore(1_000)
    got = saved(server, blobs, HandedFile("Plan.docx", kept(blobs)).argument)
    assert got["structuredContent"] == MADE
    (call,) = server.calls
    assert call["name"] == "create_file"
    assert call["arguments"] == {
        "title": "Plan",
        "contentMimeType": WORD,
        "base64Content": base64.b64encode(b"made-up Word file").decode(),
    }


@pytest.mark.parametrize("change", [{"sha256": "0" * 64}, {"size": 3}, {"more": 1}])
def test_a_file_that_is_not_the_one_kept_is_never_sent(change: dict[str, Any]) -> None:
    server, blobs = MadeUpDrive(), InMemoryBlobStore(1_000)
    file = {**HandedFile("Plan.docx", kept(blobs)).argument, **change}
    got = saved(server, blobs, file)
    assert isinstance(got, SessionFailure) and got.kind == "left_alone"
    assert server.calls == []
