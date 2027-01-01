"""Tools Google's own MCP servers lack, made on Google's plain web API.

Google's Gmail server can't delete a draft or send an email, and its Calendar
server can't delete an event without asking its own question. It can attach a file
to a draft, but only one that the model writes out inside the call. The app needs
all of these: two to undo what a run made, one to send what you said yes to, and
one to attach a file that code made. So they are listed beside the server's own
tools, and go through the same mapping file, the same review and the same yes.
"""

import base64
import re
from collections.abc import Mapping
from datetime import datetime
from email.errors import MessageError
from email.message import EmailMessage
from email.policy import SMTP
from typing import Any, cast
from urllib.parse import quote

import httpx

from lamplighter.adapters.google_files import sent_bytes
from lamplighter.adapters.mcp_wire import SessionFailure
from lamplighter.ports import HANDED_FILE_SCHEMA, BlobStore

# No tool of a server's own is named so, and a mapping file shows at a glance
# which of its tools are ours.
_OURS = "google_api/"
DELETE_DRAFT = f"{_OURS}delete_draft"
SEND_EMAIL = f"{_OURS}send_email"
SEND_FILE = f"{_OURS}send_file"
DRAFT_WITH_FILE = f"{_OURS}draft_with_file"
DELETE_EVENT = f"{_OURS}delete_event"

_MAIL = "https://gmail.googleapis.com/gmail/v1/users/me"
_EVENTS = "https://www.googleapis.com/calendar/v3/calendars/primary/events"
# JSON-RPC's own code for arguments a tool can't take: nothing ran.
_BAD_ARGUMENTS = -32602
# A made event is saved a moment after its first time stamp. A person who
# changes it by hand takes longer than this.
_SAVED_WITHIN_SECONDS = 5.0
# One plain address: no name, no list, no line break.
_ADDRESS = re.compile(r"[^\s@<>(),;:\"\\\[\]]+@[^\s@<>(),;:\"\\\[\]]+")
# How mail writes other letters in a header. Text that looks like it would be read as
# something else than what you said yes to.
_CODED = re.compile(r"=\?[^?\s]*\?[bq]\?", re.IGNORECASE)
_MOST_PEOPLE = 20
_TOO_FEW_OR_MANY = f"it must go to between 1 and {_MOST_PEOPLE} addresses"

_CHANGED_DRAFT = "You changed this draft since, so it was left as it is."
_NO_DRAFT = "It isn't among your drafts any more. It was deleted or sent."
_CHANGED_EVENT = "This event was changed since, so it was left as it is."
_NO_EVENT = "It isn't in your calendar any more."


class GmailTools:
    """Deletes a draft, saves one with a file, and sends an email.

    Satisfies ExtraTools.
    """

    def __init__(self, blobs: BlobStore) -> None:
        """Read a file to attach from `blobs`."""
        self._blobs = blobs

    def listed(self) -> list[dict[str, Any]]:
        """Give the four tools."""
        return [
            _DELETE_DRAFT_TOOL,
            _DRAFT_WITH_FILE_TOOL,
            _SEND_EMAIL_TOOL,
            _SEND_FILE_TOOL,
        ]

    async def call(
        self, http: httpx.AsyncClient, name: str, arguments: Mapping[str, Any]
    ) -> dict[str, Any] | SessionFailure:
        """Run one of the four once."""
        if name == DELETE_DRAFT:
            return await _delete_draft(http, arguments)
        if name == SEND_EMAIL:
            return await _send_email(http, arguments)
        data = await sent_bytes(self._blobs, arguments["file"])
        if isinstance(data, SessionFailure):
            return data
        if name == DRAFT_WITH_FILE:
            return await _save_draft(http, arguments, data)
        email = _email_to_send(arguments, None)
        if isinstance(email, SessionFailure):
            return email
        failed = _attach(email, arguments["file"], data)
        return failed or await _sent(http, _raw(email))


class CalendarTools:
    """Deletes an event nobody was invited to. Satisfies ExtraTools."""

    def listed(self) -> list[dict[str, Any]]:
        """Give the one tool."""
        return [_DELETE_EVENT_TOOL]

    async def call(
        self, http: httpx.AsyncClient, name: str, arguments: Mapping[str, Any]
    ) -> dict[str, Any] | SessionFailure:
        """Run it once."""
        del name
        return await _delete_event(http, arguments)


async def _delete_draft(
    http: httpx.AsyncClient, arguments: Mapping[str, Any]
) -> dict[str, Any] | SessionFailure:
    """Delete a draft that is still the one the run made.

    Google gives a draft's message a new id each time the draft is saved, so
    another id says that someone changed it. A deleted draft isn't in the
    trash and can't be brought back, so a changed one is left alone.
    """
    url = f"{_MAIL}/drafts/{_in_path(arguments['id'])}"
    there = await _asked(http, "GET", url, params={"format": "minimal"})
    if isinstance(there, SessionFailure):
        return _left(_NO_DRAFT) if there.code == 404 else _nothing_sent(there)
    message = there.get("message")
    now = cast(dict[str, Any], message).get("id") if isinstance(message, dict) else None
    if now != arguments["messageId"]:
        return _left(_CHANGED_DRAFT)
    gone = await _asked(http, "DELETE", url)
    # Deleted between the look and the delete: it is gone all the same.
    if isinstance(gone, SessionFailure) and gone.code != 404:
        return gone
    return _said("The draft is deleted.", {})


async def _delete_event(
    http: httpx.AsyncClient, arguments: Mapping[str, Any]
) -> dict[str, Any] | SessionFailure:
    """Delete an event that is still the one the run made, and tell nobody.

    Google goes on answering for a deleted event, with the state `cancelled`.
    """
    url = f"{_EVENTS}/{_in_path(arguments['id'])}"
    there = await _asked(http, "GET", url)
    if isinstance(there, SessionFailure):
        gone = there.code in (404, 410)
        return _left(_NO_EVENT) if gone else _nothing_sent(there)
    if there.get("status") == "cancelled":
        return _said("The event was already deleted.", {})
    if there.get("attendees") or _changed_after_it_was_made(there):
        return _left(_CHANGED_EVENT)
    gone = await _asked(http, "DELETE", url, params={"sendUpdates": "none"})
    if isinstance(gone, SessionFailure) and gone.code != 410:
        return gone
    return _said("The event is deleted.", {})


def _changed_after_it_was_made(event: Mapping[str, Any]) -> bool:
    # An event whose times can't be read may have been changed.
    try:
        made = datetime.fromisoformat(str(event.get("created")))
        saved = datetime.fromisoformat(str(event.get("updated")))
        return (saved - made).total_seconds() > _SAVED_WITHIN_SECONDS
    except (ValueError, TypeError):
        return True


async def _send_email(
    http: httpx.AsyncClient, arguments: Mapping[str, Any]
) -> dict[str, Any] | SessionFailure:
    """Send one email, once, and look whether it is among the sent ones.

    An email that answers another goes into the same conversation, with the
    two headers other mail programs go by.
    """
    answered = await _answered(http, arguments)
    if isinstance(answered, SessionFailure):
        return answered
    email = _email_to_send(arguments, answered)
    if isinstance(email, SessionFailure):
        return email
    return await _sent(http, _in_conversation(_raw(email), answered))


async def _save_draft(
    http: httpx.AsyncClient, arguments: Mapping[str, Any], data: bytes
) -> dict[str, Any] | SessionFailure:
    """Save one draft with a file attached. It may name nobody yet.

    The two ids it gives are the ones that its undo asks for.
    """
    answered = await _answered(http, arguments)
    if isinstance(answered, SessionFailure):
        return answered
    email = _email(arguments, answered)
    if isinstance(email, SessionFailure):
        return email
    failed = _attach(email, arguments["file"], data)
    if failed is not None:
        return failed
    message = _in_conversation(_raw(email), answered)
    made = await _asked(http, "POST", f"{_MAIL}/drafts", json={"message": message})
    if isinstance(made, SessionFailure):
        return made
    name, held = made.get("id"), made.get("message")
    inner = cast(dict[str, Any], held).get("id") if isinstance(held, dict) else None
    if not isinstance(name, str) or not isinstance(inner, str):
        # Google took it, and what it answered can't be read.
        return SessionFailure("bad_reply", "Gmail's answer held no draft.")
    file = arguments["file"]["name"]
    said = f"The draft is saved in Gmail with {file} attached. Nothing was sent."
    return _said(said, {"id": name, "messageId": inner})


async def _answered(
    http: httpx.AsyncClient, arguments: Mapping[str, Any]
) -> dict[str, Any] | SessionFailure | None:
    # The email that this one answers, if it answers one.
    name = arguments.get("replyToMessageId")
    return None if name is None else await _message_answered(http, name)


def _in_conversation(
    message: dict[str, str], answered: Mapping[str, Any] | None
) -> dict[str, str]:
    if answered is None:
        return message
    return {**message, "threadId": str(answered["threadId"])}


def _raw(email: EmailMessage) -> dict[str, str]:
    return {"raw": base64.urlsafe_b64encode(email.as_bytes()).decode("ascii")}


def _attach(
    email: EmailMessage, file: Mapping[str, Any], data: bytes
) -> SessionFailure | None:
    main, _, sub = file["media_type"].partition("/")
    try:
        email.add_attachment(data, maintype=main, subtype=sub, filename=file["name"])
    except (ValueError, MessageError):
        # A line break in the name would start another header.
        return _bad("its file has a name or a kind that no email can carry")
    return None


async def _sent(
    http: httpx.AsyncClient, body: Mapping[str, str]
) -> dict[str, Any] | SessionFailure:
    sent = await _asked(http, "POST", f"{_MAIL}/messages/send", json=body)
    if isinstance(sent, SessionFailure):
        return sent
    name = sent.get("id")
    if not isinstance(name, str):
        # Google took it, and what it answered can't be read.
        return SessionFailure("bad_reply", "Gmail's answer held no message.")
    known = {"id": name}
    if await _is_among_sent(http, name):
        return _said("The email is sent. It is among your sent emails.", known)
    return _said("Gmail took the email. It isn't among your sent emails yet.", known)


async def _message_answered(
    http: httpx.AsyncClient, name: object
) -> dict[str, Any] | SessionFailure:
    # The conversation, and the headers that tie an answer to its email.
    url = f"{_MAIL}/messages/{_in_path(name)}"
    asked = {"format": "metadata", "metadataHeaders": ["Message-ID", "References"]}
    found = await _asked(http, "GET", url, params=asked)
    if isinstance(found, SessionFailure):
        if found.code == 404:
            return _bad("replyToMessageId names no email in this account")
        return _nothing_sent(found)
    if not isinstance(found.get("threadId"), str):
        return _nothing_sent(SessionFailure("bad_reply", "The email did not read."))
    return found


def _email_to_send(
    arguments: Mapping[str, Any], answered: Mapping[str, Any] | None
) -> EmailMessage | SessionFailure:
    if not arguments["to"]:
        return _bad(_TOO_FEW_OR_MANY)
    return _email(arguments, answered)


def _email(
    arguments: Mapping[str, Any], answered: Mapping[str, Any] | None
) -> EmailMessage | SessionFailure:
    email = EmailMessage(policy=SMTP.clone(cte_type="7bit"))
    people = 0
    for field in ("to", "cc", "bcc"):
        addresses = cast(list[str], arguments.get(field) or [])
        for address in addresses:
            # A letter that only looks like another could name someone else.
            if (
                not address.isascii()
                or _ADDRESS.fullmatch(address) is None
                or "=?" in address
            ):
                return _bad(f"{field} holds something that is not one plain address")
        people += len(addresses)
        if addresses:
            email[field.capitalize()] = ", ".join(addresses)
    if people > _MOST_PEOPLE:
        return _bad(_TOO_FEW_OR_MANY)
    if _CODED.search(str(arguments["subject"])):
        return _bad("its subject looks like the code of other words")
    try:
        email["Subject"] = arguments["subject"]
        email.set_content(arguments["body"])
        _tie(email, {} if answered is None else answered)
    except (ValueError, MessageError):
        # A line break in the subject would start another header.
        return _bad("its subject must be one line of text")
    return email


def _tie(email: EmailMessage, answered: Mapping[str, Any]) -> None:
    headers = _headers_of(answered)
    name = headers.get("message-id")
    if name is None:
        return
    email["In-Reply-To"] = name
    email["References"] = " ".join([*headers.get("references", "").split(), name])


def _headers_of(message: Mapping[str, Any]) -> dict[str, str]:
    payload = message.get("payload")
    listed = (
        cast(dict[str, Any], payload).get("headers")
        if isinstance(payload, dict)
        else None
    )
    found: dict[str, str] = {}
    for each in cast(list[object], listed) if isinstance(listed, list) else []:
        header = cast(dict[str, Any], each) if isinstance(each, dict) else {}
        name, value = header.get("name"), header.get("value")
        if isinstance(name, str) and isinstance(value, str):
            found[name.lower()] = value.strip()
    return found


async def _is_among_sent(http: httpx.AsyncClient, name: str) -> bool:
    url = f"{_MAIL}/messages/{_in_path(name)}"
    found = await _asked(http, "GET", url, params={"format": "minimal"})
    if isinstance(found, SessionFailure):
        return False
    labels = found.get("labelIds")
    return isinstance(labels, list) and "SENT" in labels


async def _asked(
    http: httpx.AsyncClient,
    method: str,
    url: str,
    params: Mapping[str, str | list[str]] | None = None,
    json: Mapping[str, Any] | None = None,
) -> dict[str, Any] | SessionFailure:
    """Send one request, and give what it answered, or why it gave nothing.

    A failure that Google's own number says ran nothing is one of the kinds
    a caller counts as nothing done. Any other may have been carried out.
    """
    try:
        answer = await http.request(method, url, params=params, json=json)
    except httpx.ConnectError:
        # httpx raises this only before a byte of the request is sent.
        return SessionFailure("unreachable", "Google could not be reached.")
    except httpx.HTTPError as error:
        named = type(error).__name__
        return SessionFailure(
            "server_ended", "The connection to Google broke.", detail=named
        )
    refused = _refused(answer)
    if refused is not None:
        return refused
    if not answer.content:
        return {}
    try:
        found = answer.json()
    except ValueError:
        found = None
    if not isinstance(found, dict):
        return SessionFailure("bad_reply", "Google's answer did not read.")
    return cast(dict[str, Any], found)


def _refused(answer: httpx.Response) -> SessionFailure | None:
    status = answer.status_code
    if answer.is_success:
        return None
    if status == 401:
        return SessionFailure("sign_in_needed", "Google asked for a sign-in.")
    if status == 429:
        return SessionFailure("throttled", "Google asked to wait.", code=status)
    if status == 400:
        return _bad("Google could not read them")
    if status < 500:
        # Not allowed, or not there: Google looked at it and did nothing.
        words = f"Google refused it, with the number {status}."
        return SessionFailure("left_alone", words, code=status)
    return SessionFailure(
        "bad_reply", f"Google answered with the number {status}.", code=status
    )


def _nothing_sent(failure: SessionFailure) -> SessionFailure:
    """Say of a failed look that nothing was changed, whatever broke it.

    A sign-in that ran out keeps its kind, since a newer one mends it.
    """
    if failure.kind in ("sign_in_needed", "throttled", "unreachable", "left_alone"):
        return failure
    return SessionFailure("left_alone", f"{failure.message} Nothing was changed.")


def _left(why: str) -> SessionFailure:
    return SessionFailure("left_alone", why)


def _bad(what: str) -> SessionFailure:
    return SessionFailure(
        "protocol_error", "The arguments were refused.", _BAD_ARGUMENTS, what
    )


def _said(text: str, known: dict[str, Any]) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": text}], "structuredContent": known}


def _in_path(name: object) -> str:
    # An id is Google's own, and it still can't reach another address.
    return quote(str(name), safe="")


def _tool(
    name: str, about: str, properties: dict[str, Any], required: list[str]
) -> dict[str, Any]:
    schema = {
        "type": "object",
        "properties": properties,
        "required": required,
        "additionalProperties": False,
    }
    return {"name": name, "description": about, "inputSchema": schema}


def _people(about: str) -> dict[str, Any]:
    return {
        "type": "array",
        "items": {"type": "string"},
        "maxItems": _MOST_PEOPLE,
        "description": about,
    }


_TEXT = {"type": "string", "minLength": 1}
# Who an email goes to, and what it is about.
_ADDRESSED: dict[str, Any] = {
    "to": {**_people("Plain email addresses, with no names."), "minItems": 1},
    "cc": _people("Plain email addresses."),
    "bcc": _people("Plain email addresses."),
    "subject": {"type": "string", "description": "One line."},
}
_BODY: dict[str, Any] = {
    "type": "string",
    "description": "Plain text, with no Markdown.",
    "minLength": 1,
}
_REPLY_TO = {**_TEXT, "description": "The id of the email this one answers."}
_DELETE_DRAFT_TOOL = _tool(
    DELETE_DRAFT,
    "Delete a draft that nobody changed since it was made.",
    {"id": _TEXT, "messageId": _TEXT},
    ["id", "messageId"],
)
_DELETE_EVENT_TOOL = _tool(
    DELETE_EVENT,
    "Delete an event that nobody changed since it was made. It tells nobody.",
    {"id": _TEXT},
    ["id"],
)
_SEND_EMAIL_TOOL = _tool(
    SEND_EMAIL,
    "Send an email from this account. It is shown to the user first, who can"
    " change it and says whether it goes.",
    {
        **_ADDRESSED,
        "body": _BODY,
        "replyToMessageId": _REPLY_TO,
    },
    ["to", "subject", "body"],
)
# A model is asked for a sheet in place of `file`, which code makes from it.
_DRAFT_WITH_FILE_TOOL = _tool(
    DRAFT_WITH_FILE,
    "Save a draft in this account with a sheet attached as an Excel file. Nothing is"
    " sent. For a draft with nothing attached, use create_draft.",
    {
        "file": HANDED_FILE_SCHEMA,
        "to": _people("Plain email addresses, with no names."),
        "cc": _people("Plain email addresses."),
        "bcc": _people("Plain email addresses."),
        "subject": {"type": "string", "description": "One line."},
        "body": _BODY,
        "replyToMessageId": _REPLY_TO,
    },
    ["file", "subject", "body"],
)
# No model is given this one: it names a file that only the app can make.
_SEND_FILE_TOOL = _tool(
    SEND_FILE,
    "Send an email with a file from this account.",
    {**_ADDRESSED, "body": {"type": "string"}, "file": HANDED_FILE_SCHEMA},
    ["to", "subject", "body", "file"],
)
