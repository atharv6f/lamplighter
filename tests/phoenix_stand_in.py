"""A small HTTP server that answers as Phoenix does, on a loopback port, for tests.

It decodes each send with the same message classes the sink uses and keeps
the first copy of each span id, across projects, as Phoenix does. A test
scripts the answers: a status, how many questions pass before stored spans
show up, spans that never show up, a redirect, a body that is not JSON, or
no answer at all.
"""

import json
import re
import threading
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import (
    ExportTraceServiceRequest,
)
from opentelemetry.proto.trace.v1.trace_pb2 import Span as WireSpan

from lamplighter.ports import SESSION_ATTRIBUTE

QUESTIONS = "/graphql"
SESSIONS = "/v1/sessions/"
_ASKED_ID = re.compile(r'getSpanByOtelId\(spanId: "([0-9a-f]{16})"\)')


@dataclass
class Asked:
    """One request as it arrived: method, path, body and headers."""

    method: str
    path: str
    body: bytes
    headers: dict[str, str]

    @property
    def is_question(self) -> bool:
        return self.path == QUESTIONS

    @property
    def ids(self) -> list[str]:
        """The span ids a question asks for, in its order."""
        return _ASKED_ID.findall(json.loads(self.body)["query"])


@dataclass
class Script:
    """What the stand-in answers. Each list is used up from its front."""

    post_statuses: list[int] = field(default_factory=list[int])
    question_statuses: list[int] = field(default_factory=list[int])
    question_bodies: list[bytes] = field(default_factory=list[bytes])
    delete_statuses: list[int] = field(default_factory=list[int])
    # Questions answered before what was stored shows up.
    hidden_for: int = 0
    never_shown: set[str] = field(default_factory=set[str])
    # The models someone added to its price list, and whether it takes more.
    listed: list[str] = field(default_factory=list[str])
    refuses_models: bool = False
    redirect_to: str | None = None
    hang_posts: bool = False
    hang_questions: bool = False
    hang_deletes: bool = False


class StandIn:
    """The server's state. Every method may be called from any thread."""

    def __init__(self) -> None:
        self.script = Script()
        self.asked: list[Asked] = []
        self.bodies: list[bytes] = []
        self.requests: list[ExportTraceServiceRequest] = []
        self.spans: dict[str, tuple[str, WireSpan]] = {}
        self.answered = 0
        self.release = threading.Event()
        self.lock = threading.Lock()
        self.url = ""

    def names(self, project: str | None = None) -> dict[str, str]:
        """Give the name of each kept span, by its hex id."""
        with self.lock:
            return {
                key: span.name
                for key, (where, span) in self.spans.items()
                if project is None or where == project
            }

    def posts(self) -> list[Asked]:
        return [asked for asked in self.asked if asked.path == "/v1/traces"]

    def questions(self) -> list[Asked]:
        return [asked for asked in self.asked if asked.is_question]


def _project_of(request: ExportTraceServiceRequest) -> str:
    for kept in request.resource_spans[0].resource.attributes:
        if kept.key == "openinference.project.name":
            return kept.value.string_value
    return "default"


def _session_of(span: WireSpan) -> str | None:
    for kept in span.attributes:
        if kept.key == SESSION_ATTRIBUTE:
            return kept.value.string_value
    return None


class _Handler(BaseHTTPRequestHandler):
    stand_in: StandIn

    def log_message(self, format: str, *args: object) -> None:
        return

    def do_POST(self) -> None:
        body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
        asked = self._noted(body)
        if asked.is_question:
            self._question(asked)
        else:
            self._send(body)

    def do_DELETE(self) -> None:
        self._noted(b"")
        state = self.stand_in
        if state.script.hang_deletes:
            state.release.wait()
            return
        if self._redirected():
            return
        with state.lock:
            if state.script.delete_statuses:
                self._answer(state.script.delete_statuses.pop(0), b"")
                return
            session_id = self.path.removeprefix(SESSIONS)
            held = [
                span_id
                for span_id, (_, span) in state.spans.items()
                if _session_of(span) == session_id
            ]
            for span_id in held:
                del state.spans[span_id]
        self._answer(204 if held else 404, b"")

    def _send(self, body: bytes) -> None:
        state = self.stand_in
        with state.lock:
            state.bodies.append(body)
            status = (
                state.script.post_statuses.pop(0) if state.script.post_statuses else 200
            )
        if state.script.hang_posts:
            state.release.wait()
            return
        if self._redirected():
            return
        if status == 200:
            self._keep(body)
        self._answer(status, b"")

    def _question(self, asked: Asked) -> None:
        state = self.stand_in
        if state.script.hang_questions:
            state.release.wait()
            return
        if self._redirected():
            return
        with state.lock:
            state.answered += 1
            status = (
                state.script.question_statuses.pop(0)
                if state.script.question_statuses
                else 200
            )
            body = (
                state.script.question_bodies.pop(0)
                if state.script.question_bodies
                else None
            )
        if body is not None or status != 200:
            self._answer(status, body or b"{}")
            return
        sent = json.loads(asked.body)
        if "generativeModels" in sent["query"]:
            self._answer_list()
        elif "createModel" in sent["query"]:
            self._answer_added(sent["variables"]["input"]["name"])
        else:
            self._answer_ids(asked.ids)

    def _answer_list(self) -> None:
        own = [("made-up-built-in", "BUILT_IN")]
        added = [(name, "CUSTOM") for name in self.stand_in.script.listed]
        edges = [{"node": {"name": n, "kind": k}} for n, k in (*added, *own)]
        told = {"data": {"generativeModels": {"edges": edges}}}
        self._answer(200, json.dumps(told).encode())

    def _answer_added(self, name: str) -> None:
        script = self.stand_in.script
        if script.refuses_models:
            self._answer(200, b'{"data": null, "errors": [{"message": "no"}]}')
            return
        script.listed.append(name)
        told = {"data": {"createModel": {"model": {"name": name}}}}
        self._answer(200, json.dumps(told).encode())

    def _answer_ids(self, ids: list[str]) -> None:
        state = self.stand_in
        with state.lock:
            shown = state.answered > state.script.hidden_for
            held = {
                f"s{place}": {
                    "spanId": span_id,
                    "project": {"name": state.spans[span_id][0]},
                }
                if shown
                and span_id in state.spans
                and span_id not in state.script.never_shown
                else None
                for place, span_id in enumerate(ids)
            }
        self._answer(200, json.dumps({"data": held}).encode())

    def _noted(self, body: bytes) -> Asked:
        asked = Asked(
            method=self.command,
            path=urlsplit(self.path).path,
            body=body,
            headers={key.lower(): value for key, value in self.headers.items()},
        )
        with self.stand_in.lock:
            self.stand_in.asked.append(asked)
        return asked

    def _redirected(self) -> bool:
        target = self.stand_in.script.redirect_to
        if target is None:
            return False
        self.send_response(302)
        self.send_header("Location", target + self.path)
        self.send_header("Content-Length", "0")
        self.end_headers()
        return True

    def _keep(self, body: bytes) -> None:
        state = self.stand_in
        request = ExportTraceServiceRequest()
        request.ParseFromString(body)
        project = _project_of(request)
        with state.lock:
            state.requests.append(request)
            for scope in request.resource_spans[0].scope_spans:
                for span in scope.spans:
                    state.spans.setdefault(span.span_id.hex(), (project, span))

    def _answer(self, status: int, body: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@contextmanager
def stand_in() -> Generator[StandIn]:
    """Run a stand-in on a free loopback port for the length of the block."""
    state = StandIn()
    handler = type("Handler", (_Handler,), {"stand_in": state})
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    server.daemon_threads = True
    state.url = f"http://127.0.0.1:{server.server_address[1]}"
    thread = threading.Thread(
        target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
    )
    thread.start()
    try:
        yield state
    finally:
        state.release.set()
        server.shutdown()
        server.server_close()


def decoded_attributes(body: bytes) -> list[dict[str, str | int]]:
    """Give the text and number attributes of each span of one send."""
    request = ExportTraceServiceRequest()
    request.ParseFromString(body)
    return [
        {
            kept.key: kept.value.string_value or kept.value.int_value
            for kept in span.attributes
        }
        for span in request.resource_spans[0].scope_spans[0].spans
    ]
