"""The bench's made-up MCP server: one service's tools, over standard input and output.

Run as `python fake_server.py --service <name> --tools <file> --revision
modern|legacy`, with `FAKE_DATA` naming the task's made-up data and
`FAKE_STATE` the file it keeps every call in. It imports only the standard
library. Reads answer from the data; each service's few changes write
into the state's `items`, which a task's check reads after the trial.
"""

import argparse
import json
import os
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

MODERN = "2026-07-28"
LEGACY = "2025-11-25"
META_VERSION = "io.modelcontextprotocol/protocolVersion"

type Json = dict[str, Any]


class Refused(Exception):
    """A call the service turns down, with the words a real one would give."""


def main() -> None:
    """Serve one client until its input ends."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--service", choices=sorted(CHANGES), required=True)
    parser.add_argument("--tools", required=True)
    parser.add_argument("--revision", choices=("modern", "legacy"), required=True)
    options = parser.parse_args()
    tools = cast(list[Json], json.loads(Path(options.tools).read_text()))
    data = cast(Json, json.loads(Path(os.environ["FAKE_DATA"]).read_text()))
    state_path = Path(os.environ["FAKE_STATE"])
    # The state is read back, so a server started again keeps what it did.
    state = cast(Json, json.loads(state_path.read_text()))
    server = _Server(options.service, options.revision, tools, data, state, state_path)
    for line in sys.stdin:
        server.take(cast(Json, json.loads(line)))


class _Server:
    def __init__(
        self,
        service: str,
        revision: str,
        tools: list[Json],
        data: Json,
        state: Json,
        state_path: Path,
    ) -> None:
        self.service = service
        self.revision = revision
        self.tools = tools
        self.names = {tool["name"] for tool in tools}
        self.data = data
        self.state = state
        self.state_path = state_path
        self.initialized = False

    def take(self, message: Json) -> None:
        method = message.get("method")
        if method == "notifications/initialized":
            self.initialized = True
        if method is None or method.startswith("notifications/"):
            return
        self.answer(message["id"], method, cast(Json, message.get("params", {})))

    def answer(self, request_id: object, method: str, params: Json) -> None:
        if method == "server/discover" and self.revision == "modern":
            versions = {"resultType": "complete", "supportedVersions": [MODERN]}
            self.reply(request_id, {**versions, "capabilities": {"tools": {}}})
        elif method == "initialize" and self.revision == "legacy":
            info = {"name": f"made-up {self.service}"}
            self.reply(
                request_id,
                {"protocolVersion": LEGACY, "capabilities": {}, "serverInfo": info},
            )
        elif not self.opened(params):
            self.error(request_id, -32602, "The session is not open.")
        elif method == "tools/list":
            self.reply(request_id, {"tools": self.tools})
        elif method == "tools/call":
            self.call(request_id, params)
        else:
            self.error(request_id, -32601, "Method not found")

    def opened(self, params: Json) -> bool:
        if self.revision == "legacy":
            return self.initialized
        meta = cast(Json, params.get("_meta", {}))
        return meta.get(META_VERSION) == MODERN

    def call(self, request_id: object, params: Json) -> None:
        name = params.get("name")
        arguments = params.get("arguments", {})
        if name not in self.names or not isinstance(arguments, dict):
            self.error(request_id, -32602, f"Unknown tool or arguments: {name}")
            return
        name, arguments = cast(str, name), cast(Json, arguments)
        items = self.state["items"]
        before = json.dumps(items, sort_keys=True)
        change = CHANGES[self.service].get(name)
        try:
            found = (
                change(arguments, items)
                if change is not None
                else _read(self.data, name, arguments)
            )
        except Refused as refused:
            found = None
            result: Json = {
                "content": [{"type": "text", "text": str(refused)}],
                "isError": True,
            }
        else:
            text = {"type": "text", "text": json.dumps(found)}
            result = {"content": [text], "structuredContent": found}
        changed = json.dumps(items, sort_keys=True) != before
        self.state["calls"].append(
            {"tool": name, "arguments": arguments, "changed": changed}
        )
        self.save()
        self.reply(request_id, result)

    def save(self) -> None:
        # Whole, through a rename, so a check never reads half a state.
        part = self.state_path.with_name(self.state_path.name + ".part")
        part.write_text(json.dumps(self.state, indent=2))
        part.replace(self.state_path)

    def reply(self, request_id: object, result: Json) -> None:
        self.send({"jsonrpc": "2.0", "id": request_id, "result": result})

    def error(self, request_id: object, code: int, words: str) -> None:
        error = {"code": code, "message": words}
        self.send({"jsonrpc": "2.0", "id": request_id, "error": error})

    def send(self, message: Json) -> None:
        sys.stdout.write(json.dumps(message) + "\n")
        sys.stdout.flush()


def _read(data: Json, tool: str, arguments: Json) -> Json:
    """Answer a read from the task's data.

    `reads.<tool>` is `{"answer": ...}` for one answer to every call, or
    `{"by": [names], "answers": {key: ...}}`, where the key is the values
    of those arguments joined by `/`.
    """
    entry = cast(Json | None, data.get("reads", {}).get(tool))
    if entry is None:
        raise Refused(f"{tool} found nothing.")
    if "answer" in entry:
        return cast(Json, entry["answer"])
    key = "/".join(_key_part(arguments.get(name)) for name in entry["by"])
    if key not in entry["answers"]:
        raise Refused(f"{tool} found nothing for {key}.")
    return cast(Json, entry["answers"][key])


def _key_part(value: object) -> str:
    if isinstance(value, float) and value.is_integer():
        # A JSON number 7 may come as 7.0.
        value = int(value)
    return value if isinstance(value, str) else json.dumps(value)


def _added(items: Json, kind: str, item: Json) -> Json:
    """Keep a new item under `kind`, with an id made from its place."""
    kept = cast(list[Json], items.setdefault(kind, []))
    taken = {each["id"] for each in kept}
    # Never an id still held, though an item before it may be gone.
    place = len(kept) + 1
    while f"{kind}-{place}" in taken:
        place += 1
    made = {"id": f"{kind}-{place}", **item}
    kept.append(made)
    return made


def _gone(items: Json, kind: str, item_id: str) -> Json:
    """Take an item away, as the undo of its making does."""
    kept = cast(list[Json], items.get(kind, []))
    left = [each for each in kept if each["id"] != item_id]
    if len(left) == len(kept):
        raise Refused(f"There is nothing named {item_id}.")
    items[kind] = left
    return {"deleted": item_id}


# Calendar


def _create_event(arguments: Json, items: Json) -> Json:
    return _added(items, "events", arguments)


def _delete_event(arguments: Json, items: Json) -> Json:
    return _gone(items, "events", arguments["id"])


# Gmail


def _create_draft(arguments: Json, items: Json) -> Json:
    made = _added(items, "drafts", arguments)
    # As the real one answers: the message inside the draft has its own id.
    return {**made, "messageId": f"message-of-{made['id']}"}


def _delete_draft(arguments: Json, items: Json) -> Json:
    return _gone(items, "drafts", arguments["id"])


def _send_email(arguments: Json, items: Json) -> Json:
    return _added(items, "emails", arguments)


def _send_file(arguments: Json, items: Json) -> Json:
    return _added(items, "emails", arguments)


# Drive


def _create_file(arguments: Json, items: Json) -> Json:
    # As the real one, it tells of the file and never gives its bytes back.
    named = {"title": arguments["title"], "mimeType": arguments["contentMimeType"]}
    made = _added(
        items, "files", {**named, "base64Content": arguments["base64Content"]}
    )
    return {"id": made["id"], **named, "viewUrl": f"https://drive.example/{made['id']}"}


def _save_copy(arguments: Json, items: Json) -> Json:
    # The app's own tool, which the real server never sees.
    return _added(items, "files", arguments)


def _trash_file(arguments: Json, items: Json) -> Json:
    return _gone(items, "files", arguments["fileId"])


def _label_message(arguments: Json, items: Json) -> Json:
    labels = cast(dict[str, list[str]], items.setdefault("labels", {}))
    message = cast(str, arguments["messageId"])
    labels[message] = sorted({*labels.get(message, []), *arguments["labelIds"]})
    return {}


def _unlabel_message(arguments: Json, items: Json) -> Json:
    labels = cast(dict[str, list[str]], items.setdefault("labels", {}))
    message = cast(str, arguments["messageId"])
    kept = set(labels.get(message, [])) - set(arguments["labelIds"])
    labels[message] = sorted(kept)
    return {}


# GitHub


def _review_write(arguments: Json, items: Json) -> Json:
    reviews = cast(list[Json], items.setdefault("reviews", []))
    pending = _pending(reviews, arguments)
    method = arguments["method"]
    if method == "create":
        if pending is not None:
            raise Refused("You already have a pending review on this pull request.")
        state = arguments.get("event", "PENDING")
        review: Json = {**_pull(arguments), "state": state, "comments": []}
        return _added(items, "reviews", {**review, "body": arguments.get("body", "")})
    if pending is None:
        raise Refused("There is no pending review on this pull request.")
    if method == "submit_pending":
        pending["state"] = arguments.get("event", "COMMENT")
        return pending
    if method == "delete_pending":
        reviews.remove(pending)
        return {"deleted": pending["id"]}
    raise Refused(f"The made-up server does not {method}.")


def _comment(arguments: Json, items: Json) -> Json:
    pending = _pending(cast(list[Json], items.get("reviews", [])), arguments)
    if pending is None:
        raise Refused("There is no pending review on this pull request.")
    comment = {
        key: arguments[key]
        for key in ("path", "body", "subjectType", "line", "side")
        if key in arguments
    }
    pending["comments"].append(comment)
    return comment


def _pending(reviews: list[Json], arguments: Json) -> Json | None:
    pull = _pull(arguments)
    return next(
        (
            review
            for review in reviews
            if review["state"] == "PENDING"
            and {key: review[key] for key in pull} == pull
        ),
        None,
    )


def _pull(arguments: Json) -> Json:
    number = arguments["pullNumber"]
    return {
        "owner": arguments["owner"],
        "repo": arguments["repo"],
        "pullNumber": int(number) if float(number).is_integer() else number,
    }


def _create_branch(arguments: Json, items: Json) -> Json:
    return _added(items, "branches", arguments)


def _push_files(arguments: Json, items: Json) -> Json:
    return _added(items, "pushes", arguments)


def _create_pull_request(arguments: Json, items: Json) -> Json:
    return _added(items, "pulls", arguments)


# Notion


def _create_pages(arguments: Json, items: Json) -> Json:
    made = [_added(items, "pages", page) for page in arguments.get("pages", [])]
    return {"pages": [{"id": page["id"]} for page in made]}


def _delete_pages(arguments: Json, items: Json) -> Json:
    # A page moved to Trash is kept, as Notion keeps it, marked as there.
    pages = {page["id"]: page for page in cast(list[Json], items.get("pages", []))}
    for page_id in arguments["page_ids"]:
        if page_id not in pages:
            raise Refused(f"There is no page {page_id}.")
    for page_id in arguments["page_ids"]:
        pages[page_id]["in_trash"] = True
    return {"deleted": arguments["page_ids"]}


# Slack


def _save_draft(arguments: Json, items: Json) -> Json:
    return _added(items, "drafts", arguments)


def _send_message(arguments: Json, items: Json) -> Json:
    return _added(items, "messages", arguments)


# The tools of each service that change something. Every other tool reads.
CHANGES: dict[str, dict[str, Callable[[Json, Json], Json]]] = {
    "calendar": {
        "create_event": _create_event,
        "google_api/delete_event": _delete_event,
    },
    "drive": {
        "create_file": _create_file,
        "google_api/save_copy": _save_copy,
        "trash_file": _trash_file,
    },
    "gmail": {
        "create_draft": _create_draft,
        "google_api/delete_draft": _delete_draft,
        "google_api/draft_with_file": _create_draft,
        "google_api/send_email": _send_email,
        "google_api/send_file": _send_file,
        "label_message": _label_message,
        "unlabel_message": _unlabel_message,
    },
    "github": {
        "pull_request_review_write": _review_write,
        "add_comment_to_pending_review": _comment,
        "create_branch": _create_branch,
        "push_files": _push_files,
        "create_pull_request": _create_pull_request,
    },
    "notion": {
        "notion-create-pages": _create_pages,
        "notion-delete-pages": _delete_pages,
    },
    "slack": {
        "slack_send_message_draft": _save_draft,
        "slack_send_message": _send_message,
    },
}


if __name__ == "__main__":
    main()
