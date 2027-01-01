"""The app's own Gmail and Calendar tools, against a made-up Google on httpx's mock."""

import asyncio
import base64
import json
from email import message_from_bytes
from email.message import EmailMessage
from email.policy import default
from typing import Any

import httpx
import pytest

from lamplighter.adapters.extra_tools import ExtraTools, ServerCall
from lamplighter.adapters.google_tools import (
    DELETE_DRAFT,
    DELETE_EVENT,
    DRAFT_WITH_FILE,
    SEND_EMAIL,
    SEND_FILE,
    CalendarTools,
    GmailTools,
)
from lamplighter.adapters.in_memory import InMemoryBlobStore
from lamplighter.adapters.mcp_http import HttpTransport
from lamplighter.adapters.mcp_session import McpSession
from lamplighter.adapters.mcp_wire import MODERN, SessionFailure
from lamplighter.ports import BlobHandle, HandedFile, Secret

TOKEN = "made-up-google-token"
MAIL = "/gmail/v1/users/me"
EVENTS = "/calendar/v3/calendars/primary/events"
DRAFT = {"id": "r-1", "messageId": "m-1"}
EMAIL: dict[str, Any] = {
    "to": ["mira@example.com"],
    "subject": "Thursday",
    "body": "Hi Mira,\nThursday works.\n",
}
MADE = "2026-12-27T10:00:00.000Z"

# Files are read from here, and only by a test that sends one.
GMAIL = GmailTools(InMemoryBlobStore(1_000))

type Answer = httpx.Response | httpx.HTTPError


class MadeUpGoogle:
    """Answers each request from a list by its method and path, and keeps them all."""

    def __init__(self, **answers: Answer) -> None:
        self.answers = answers
        self.asked: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.asked.append(request)
        key = request.method.lower()
        if key == "get" and any(each.method == "POST" for each in self.asked):
            key = "get_after"
        answer = self.answers[key]
        if isinstance(answer, httpx.HTTPError):
            raise answer
        return answer

    def did(self) -> list[tuple[str, str]]:
        return [(each.method, each.url.path) for each in self.asked]


def ran(
    google: MadeUpGoogle, tools: ExtraTools, name: str, arguments: dict[str, Any]
) -> dict[str, Any] | SessionFailure:
    async def scenario() -> dict[str, Any] | SessionFailure:
        async with httpx.AsyncClient(transport=httpx.MockTransport(google)) as http:
            got = await tools.call(http, name, arguments)
            assert not isinstance(got, ServerCall)
            return got

    return asyncio.run(scenario())


def said(got: dict[str, Any] | SessionFailure) -> str:
    assert isinstance(got, dict), got
    return got["content"][0]["text"]


def draft(message: str) -> httpx.Response:
    return httpx.Response(200, json={"id": "r-1", "message": {"id": message}})


def event(**fields: Any) -> httpx.Response:
    plain = {"id": "e-1", "status": "confirmed", "created": MADE, "updated": MADE}
    return httpx.Response(200, json={**plain, **fields})


def test_a_draft_nobody_changed_is_deleted() -> None:
    google = MadeUpGoogle(get=draft("m-1"), delete=httpx.Response(204))
    assert said(ran(google, GMAIL, DELETE_DRAFT, DRAFT)) == ("The draft is deleted.")
    assert google.did() == [
        ("GET", f"{MAIL}/drafts/r-1"),
        ("DELETE", f"{MAIL}/drafts/r-1"),
    ]


def test_a_changed_draft_is_left_alone() -> None:
    google = MadeUpGoogle(get=draft("m-2"))
    got = ran(google, GMAIL, DELETE_DRAFT, DRAFT)
    assert isinstance(got, SessionFailure)
    assert (got.kind, got.message) == (
        "left_alone",
        "You changed this draft since, so it was left as it is.",
    )
    assert len(google.asked) == 1


def test_a_draft_that_is_gone_is_said_to_be_deleted_or_sent() -> None:
    got = ran(
        MadeUpGoogle(get=httpx.Response(404)),
        GMAIL,
        DELETE_DRAFT,
        DRAFT,
    )
    assert isinstance(got, SessionFailure)
    assert got.kind == "left_alone" and "deleted or sent" in got.message


def test_a_draft_deleted_between_the_look_and_the_delete_is_gone() -> None:
    google = MadeUpGoogle(get=draft("m-1"), delete=httpx.Response(404))
    assert said(ran(google, GMAIL, DELETE_DRAFT, DRAFT))


def test_an_id_cannot_reach_another_address() -> None:
    google = MadeUpGoogle(get=httpx.Response(404))
    ran(
        google,
        GMAIL,
        DELETE_DRAFT,
        {"id": "../messages/x?y", "messageId": "m"},
    )
    assert google.asked[0].url.raw_path.startswith(
        f"{MAIL}/drafts/..%2Fmessages%2Fx%3Fy?".encode()
    )


def test_an_event_nobody_changed_is_deleted_and_nobody_is_told() -> None:
    saved = "2026-12-27T10:00:01.500Z"
    google = MadeUpGoogle(get=event(updated=saved), delete=httpx.Response(204))
    assert said(ran(google, CalendarTools(), DELETE_EVENT, {"id": "e-1"})) == (
        "The event is deleted."
    )
    assert google.did()[1] == ("DELETE", f"{EVENTS}/e-1")
    assert google.asked[1].url.params["sendUpdates"] == "none"


@pytest.mark.parametrize(
    "fields",
    [
        {"updated": "2026-12-27T10:02:00.000Z"},
        {"attendees": [{"email": "mira@example.com"}]},
        {"updated": None},
    ],
    ids=["saved later", "someone invited", "no time"],
)
def test_a_changed_event_is_left_alone(fields: dict[str, Any]) -> None:
    google = MadeUpGoogle(get=event(**fields))
    got = ran(google, CalendarTools(), DELETE_EVENT, {"id": "e-1"})
    assert isinstance(got, SessionFailure)
    assert got.kind == "left_alone" and "changed since" in got.message
    assert len(google.asked) == 1


def test_an_event_already_deleted_is_done() -> None:
    google = MadeUpGoogle(get=event(status="cancelled"))
    assert said(ran(google, CalendarTools(), DELETE_EVENT, {"id": "e-1"})) == (
        "The event was already deleted."
    )
    assert len(google.asked) == 1


def test_a_look_that_breaks_off_changed_nothing() -> None:
    google = MadeUpGoogle(get=httpx.ReadError("made up"))
    got = ran(google, GMAIL, DELETE_DRAFT, DRAFT)
    assert isinstance(got, SessionFailure) and got.kind == "left_alone"


def test_a_delete_that_breaks_off_may_have_happened() -> None:
    google = MadeUpGoogle(get=draft("m-1"), delete=httpx.ReadError("made up"))
    got = ran(google, GMAIL, DELETE_DRAFT, DRAFT)
    assert isinstance(got, SessionFailure) and got.kind == "server_ended"


def sent_email(google: MadeUpGoogle) -> tuple[EmailMessage, dict[str, Any]]:
    [post] = [each for each in google.asked if each.method == "POST"]
    assert post.url.path == f"{MAIL}/messages/send"
    body = json.loads(post.content)
    read = message_from_bytes(base64.urlsafe_b64decode(body["raw"]), policy=default)
    assert isinstance(read, EmailMessage)
    return read, body


def labelled(*labels: str) -> httpx.Response:
    return httpx.Response(200, json={"id": "m-9", "labelIds": list(labels)})


def test_an_email_is_sent_once_and_looked_up_among_the_sent() -> None:
    google = MadeUpGoogle(
        post=httpx.Response(200, json={"id": "m-9"}), get_after=labelled("SENT")
    )
    arguments = {**EMAIL, "subject": "Thursday, café", "bcc": ["me@example.com"]}
    got = ran(google, GMAIL, SEND_EMAIL, arguments)
    assert said(got) == "The email is sent. It is among your sent emails."
    email, body = sent_email(google)
    assert email["To"] == "mira@example.com" and email["Bcc"] == "me@example.com"
    assert email["Subject"] == "Thursday, café" and "Cc" not in email
    assert email.get_content().replace("\r\n", "\n") == EMAIL["body"]
    assert "threadId" not in body
    assert google.did()[1] == ("GET", f"{MAIL}/messages/m-9")


def test_an_email_not_found_among_the_sent_is_not_said_to_be_there() -> None:
    google = MadeUpGoogle(
        post=httpx.Response(200, json={"id": "m-9"}), get_after=httpx.Response(500)
    )
    assert "isn't among" in said(ran(google, GMAIL, SEND_EMAIL, EMAIL))
    # Gmail has the message, and it hasn't gone yet.
    waits = httpx.Response(200, json={"id": "m-9", "labelIds": ["DRAFT"]})
    google = MadeUpGoogle(post=httpx.Response(200, json={"id": "m-9"}), get_after=waits)
    assert "isn't among" in said(ran(google, GMAIL, SEND_EMAIL, EMAIL))


def test_an_answer_goes_into_the_same_conversation() -> None:
    headers = [
        {"name": "Message-Id", "value": "<b@example.com>"},
        {"name": "References", "value": "<a@example.com>"},
    ]
    google = MadeUpGoogle(
        get=httpx.Response(
            200, json={"id": "m-5", "threadId": "t-5", "payload": {"headers": headers}}
        ),
        post=httpx.Response(200, json={"id": "m-9"}),
        get_after=labelled("SENT"),
    )
    said(
        ran(
            google,
            GMAIL,
            SEND_EMAIL,
            {**EMAIL, "replyToMessageId": "m-5"},
        )
    )
    email, body = sent_email(google)
    assert body["threadId"] == "t-5"
    assert email["In-Reply-To"] == "<b@example.com>"
    assert email["References"] == "<a@example.com> <b@example.com>"


@pytest.mark.parametrize(
    "change",
    [
        {"to": []},
        {"to": ["Mira <mira@example.com>"]},
        {"to": ["mira@example.com, eve@example.com"]},
        {"to": ["mira@example.com\r\nBcc: eve@example.com"]},
        {"to": ["mira@ex\u0430mple.com"]},
        {"cc": [f"p{n}@example.com" for n in range(20)]},
        {"subject": "Hi\r\nBcc: eve@example.com"},
        {"subject": "=?utf-8?q?other_words?="},
        {"to": ["=?utf-8?q?eve=40example.com=2C?=@example.com"]},
    ],
    ids=[
        "nobody",
        "a name",
        "two in one",
        "a header",
        "a lookalike",
        "many",
        "subject",
        "a subject in code",
        "an address in code",
    ],
)
def test_an_email_with_wrong_parts_is_not_sent(change: dict[str, Any]) -> None:
    google = MadeUpGoogle()
    got = ran(google, GMAIL, SEND_EMAIL, {**EMAIL, **change})
    assert isinstance(got, SessionFailure) and got.code == -32602
    assert google.asked == []


@pytest.mark.parametrize(
    ("answer", "kind"),
    [
        (httpx.Response(401), "sign_in_needed"),
        (httpx.Response(403), "left_alone"),
        (httpx.Response(429), "throttled"),
        (httpx.Response(503), "bad_reply"),
        (httpx.ConnectError("made up"), "unreachable"),
        (httpx.ReadError("made up"), "server_ended"),
        (httpx.Response(200, text="?"), "bad_reply"),
        (httpx.Response(200, json={}), "bad_reply"),
    ],
)
def test_a_send_that_fails_says_whether_it_may_have_gone(
    answer: Answer, kind: str
) -> None:
    google = MadeUpGoogle(post=answer)
    got = ran(google, GMAIL, SEND_EMAIL, EMAIL)
    assert isinstance(got, SessionFailure) and got.kind == kind
    assert len(google.asked) == 1


class ServerWithGoogle:
    """A made-up MCP server of one tool, and Google beside it."""

    def __init__(self) -> None:
        self.hosts: list[str] = []
        self.tokens: set[str] = set()

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.hosts.append(request.url.host)
        self.tokens.add(request.headers["authorization"])
        if request.url.host == "gmail.googleapis.com":
            return draft("m-1") if request.method == "GET" else httpx.Response(204)
        body = json.loads(request.content)
        results: dict[str, dict[str, Any]] = {
            "server/discover": {
                "supportedVersions": [MODERN],
                "capabilities": {"tools": {}},
            },
            "tools/list": {"tools": [{"name": "search", "inputSchema": {}}]},
        }
        return httpx.Response(
            200,
            json={
                "jsonrpc": "2.0",
                "id": body["id"],
                "result": results[body["method"]],
            },
        )


def test_the_tools_are_listed_beside_the_servers_and_never_reach_it() -> None:
    server = ServerWithGoogle()

    async def scenario() -> tuple[Any, Any]:
        transport = HttpTransport(
            "https://mcp.example.com/mcp",
            httpx.MockTransport(server),
            GMAIL,
        )
        transport.use_token(Secret("made_up", TOKEN))
        session = McpSession(transport, "gmail", "1")
        assert await session.open() is None
        listed = await session.list_tools(5)
        server.hosts.clear()
        got = await session.call_tool(DELETE_DRAFT, DRAFT, 5)
        await session.close()
        return listed, got

    listed, got = asyncio.run(scenario())
    assert [tool["name"] for tool in listed] == [
        "search",
        DELETE_DRAFT,
        DRAFT_WITH_FILE,
        SEND_EMAIL,
        SEND_FILE,
    ]
    assert said(got) == "The draft is deleted."
    assert server.hosts == ["gmail.googleapis.com"] * 2
    assert server.tokens == {f"Bearer {TOKEN}"}


MADE_DRAFT = httpx.Response(200, json={"id": "r-1", "message": {"id": "m-1"}})


def drafted(
    google: MadeUpGoogle, **more: Any
) -> tuple[dict[str, Any], EmailMessage, dict[str, Any]]:
    """Save a draft with a made-up file, and give the answer and what Gmail was sent."""
    blobs = InMemoryBlobStore(1_000)
    kept = asyncio.run(blobs.put(b"made-up Excel file", "application/x-made-up"))
    assert isinstance(kept, BlobHandle)
    arguments = {**EMAIL, "file": HandedFile("May.xlsx", kept).argument, **more}
    got = ran(google, GmailTools(blobs), DRAFT_WITH_FILE, arguments)
    assert isinstance(got, dict), got
    [post] = [each for each in google.asked if each.method == "POST"]
    # The drafts, and never the place that sends.
    assert post.url.path == f"{MAIL}/drafts"
    message = json.loads(post.content)["message"]
    read = message_from_bytes(base64.urlsafe_b64decode(message["raw"]), policy=default)
    assert isinstance(read, EmailMessage)
    return got, read, message


def test_a_draft_is_saved_with_its_file_and_its_undo_deletes_it() -> None:
    got, email, message = drafted(MadeUpGoogle(post=MADE_DRAFT))
    assert said(got) == (
        "The draft is saved in Gmail with May.xlsx attached. Nothing was sent."
    )
    # What the undo asks for, by the names it reads them by.
    assert got["structuredContent"] == DRAFT
    assert (email["To"], email["Subject"]) == ("mira@example.com", "Thursday")
    (file,) = email.iter_attachments()
    assert file.get_filename() == "May.xlsx"
    assert file.get_payload(decode=True) == b"made-up Excel file"
    assert "threadId" not in message


def test_a_draft_may_name_nobody_yet() -> None:
    _, email, _ = drafted(MadeUpGoogle(post=MADE_DRAFT), to=[])
    assert "To" not in email


def test_a_draft_that_answers_an_email_goes_into_its_conversation() -> None:
    headers = [{"name": "Message-ID", "value": "<b@example.com>"}]
    found = {"id": "m-5", "threadId": "t-5", "payload": {"headers": headers}}
    google = MadeUpGoogle(get=httpx.Response(200, json=found), post=MADE_DRAFT)
    _, email, message = drafted(google, replyToMessageId="m-5")
    assert message["threadId"] == "t-5"
    assert email["In-Reply-To"] == "<b@example.com>"


@pytest.mark.parametrize("answer", [{}, {"id": "r-1"}, {"message": {"id": "m-1"}}])
def test_a_draft_that_gmail_does_not_name_is_not_said_to_be_saved(
    answer: dict[str, Any],
) -> None:
    blobs = InMemoryBlobStore(1_000)
    kept = asyncio.run(blobs.put(b"made-up", "application/x-made-up"))
    assert isinstance(kept, BlobHandle)
    arguments = {**EMAIL, "file": HandedFile("May.xlsx", kept).argument}
    google = MadeUpGoogle(post=httpx.Response(200, json=answer))
    got = ran(google, GmailTools(blobs), DRAFT_WITH_FILE, arguments)
    assert isinstance(got, SessionFailure) and got.kind == "bad_reply"


def test_an_email_carries_the_file_your_yes_was_to() -> None:
    google = MadeUpGoogle(
        post=httpx.Response(200, json={"id": "m-9"}), get_after=labelled("SENT")
    )
    blobs = InMemoryBlobStore(1_000)
    kept = asyncio.run(blobs.put(b"made-up Word file", "application/x-made-up"))
    assert isinstance(kept, BlobHandle)
    file = HandedFile("Plan für Mai.docx", kept).argument
    said(ran(google, GmailTools(blobs), SEND_FILE, {**EMAIL, "body": "", "file": file}))
    email, _ = sent_email(google)
    (sent,) = email.iter_attachments()
    assert sent.get_filename() == "Plan für Mai.docx"
    assert sent.get_content_type() == "application/x-made-up"
    assert sent.get_payload(decode=True) == b"made-up Word file"


@pytest.mark.parametrize(
    ("change", "kind"),
    [
        ({"sha256": "0" * 64}, "left_alone"),
        ({"size": 1}, "left_alone"),
        ({"name": "a\nBcc: x@example.com"}, "protocol_error"),
    ],
    ids=["not kept", "another size", "a header"],
)
def test_an_email_whose_file_is_wrong_is_not_sent(
    change: dict[str, Any], kind: str
) -> None:
    google = MadeUpGoogle()
    blobs = InMemoryBlobStore(1_000)
    kept = asyncio.run(blobs.put(b"made-up", "application/x-made-up"))
    assert isinstance(kept, BlobHandle)
    file = {**HandedFile("Plan.docx", kept).argument, **change}
    got = ran(google, GmailTools(blobs), SEND_FILE, {**EMAIL, "file": file})
    assert isinstance(got, SessionFailure) and got.kind == kind
    assert google.asked == []
