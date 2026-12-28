"""A small HTTP server that answers as Phoenix does, on a loopback port, for tests.

It decodes each send with the same message classes the sink uses and keeps
the first copy of each span id, across projects, as Phoenix does. A trace
stays in the project and the session it first came in, and a session's name
is one over all projects, as there. A test
scripts the answers: a status, how many questions pass before stored spans
show up, spans that never show up, a redirect, a body that is not JSON, or
no answer at all.
"""

import ast
import base64
import json
import re
import threading
from collections.abc import Generator, Iterable
from contextlib import contextmanager
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlsplit

from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import (
    ExportTraceServiceRequest,
)
from opentelemetry.proto.trace.v1.trace_pb2 import Span as WireSpan

from lamplighter.ports import SESSION_ATTRIBUTE

SESSION_NAME = "session.id"
QUESTIONS = "/graphql"
PROJECTS = "/v1/projects/"
_ASKED_TRACE = re.compile(r'getTraceByOtelId\(traceId: "([0-9a-f]{32})"\)')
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
        self.spans: dict[str, WireSpan] = {}
        # The session of each trace, and the project of each, by their names.
        self.sessions: dict[str, str] = {}
        self.projects: dict[str, str] = {}
        # Each project that lost a session, which stays with no trace in it.
        self.emptied: set[str] = set()
        self.answered = 0
        self.release = threading.Event()
        self.lock = threading.Lock()
        self.url = ""

    def names(self, project: str | None = None) -> dict[str, str]:
        """Give the name of each kept span, by its hex id."""
        with self.lock:
            return {
                key: span.name
                for key, span in self.spans.items()
                if project is None or self.projects[span.trace_id.hex()] == project
            }

    def filed(self) -> dict[str, tuple[str, str]]:
        """Give the project and the session of each trace held, by its hex id."""
        with self.lock:
            return {k: (self.projects[k], self.sessions[k]) for k in self.sessions}

    def posts(self) -> list[Asked]:
        return [asked for asked in self.asked if asked.path == "/v1/traces"]

    def questions(self) -> list[Asked]:
        return [asked for asked in self.asked if asked.is_question]


def _project_of(request: ExportTraceServiceRequest) -> str:
    for kept in request.resource_spans[0].resource.attributes:
        if kept.key == "openinference.project.name":
            return kept.value.string_value
    return "default"


def _text_of(span: WireSpan, name: str) -> str | None:
    for kept in span.attributes:
        if kept.key == name:
            return kept.value.string_value
    return None


def _session_of(span: WireSpan) -> str:
    # The conversation's name only fills in for a session's own.
    return _text_of(span, SESSION_NAME) or _text_of(span, SESSION_ATTRIBUTE) or ""


def own_id(name: str) -> str:
    """Give the made-up id this stand-in gives a project or session of this name."""
    return base64.urlsafe_b64encode(f"made-up:{name}".encode()).decode()


def _edges(nodes: Iterable[object]) -> dict[str, object]:
    return {"edges": [{"node": node} for node in nodes]}


def _session_shown(name: str) -> dict[str, object]:
    return {"id": own_id(name), "sessionId": name}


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
            name = unquote(self.path.rsplit("/", 1)[1])
            of = state.projects if self.path.startswith(PROJECTS) else state.sessions
            held = {key for key, each in of.items() if name in (each, own_id(each))}
            known = bool(held) or name in map(own_id, state.emptied)
            state.emptied = {each for each in state.emptied if own_id(each) != name}
            self._drop(held)
        self._answer(204 if known else 404, b"")

    def _drop(self, traces: set[str]) -> None:
        state = self.stand_in
        for trace_id in traces:
            state.emptied.add(state.projects.pop(trace_id))
            del state.sessions[trace_id]
        state.spans = {
            key: span
            for key, span in state.spans.items()
            if span.trace_id.hex() not in traces
        }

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
        elif "getTraceByOtelId" in sent["query"]:
            self._answer_traces(_ASKED_TRACE.findall(sent["query"]))
        elif "sessionFilterCondition" in sent["query"]:
            self._answer_chat(sent["variables"])
        elif "traceCount" in sent["query"]:
            self._answer_counts()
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
                f"s{place}": self._span_shown(span_id)
                if shown
                and span_id in state.spans
                and span_id not in state.script.never_shown
                else None
                for place, span_id in enumerate(ids)
            }
        self._answer(200, json.dumps({"data": held}).encode())

    def _span_shown(self, span_id: str) -> dict[str, object]:
        state = self.stand_in
        trace_id = state.spans[span_id].trace_id.hex()
        return {
            "spanId": span_id,
            "project": {"id": own_id(state.projects[trace_id])},
            "trace": {"session": {"id": own_id(state.sessions[trace_id])}},
        }

    def _answer_traces(self, trace_ids: list[str]) -> None:
        state = self.stand_in
        with state.lock:
            held = {
                f"t{place}": {
                    "project": {"name": state.projects[trace_id]},
                    "session": _session_shown(state.sessions[trace_id]),
                }
                if trace_id in state.sessions
                else None
                for place, trace_id in enumerate(trace_ids)
            }
        self._answer(200, json.dumps({"data": held}).encode())

    def _answer_chat(self, asked: dict[str, str]) -> None:
        """Answer which sessions of each project have a name and a chat's spans."""
        state = self.stand_in
        end = ast.literal_eval(asked["named"].removesuffix(" in session_id"))
        chat_id = ast.literal_eval(asked["filed"].split(" == ")[1])
        with state.lock:
            projects = [
                {
                    "id": own_id(project),
                    "name": project,
                    "sessions": _edges(
                        _session_shown(name)
                        | {"traces": _edges(self._traces_shown(name, chat_id))}
                        for name in self._sessions_in(project)
                        if end in name
                    ),
                }
                for project in sorted(set(state.projects.values()))
            ]
        told = {"data": {"projects": _edges(projects)}}
        self._answer(200, json.dumps(told).encode())

    def _sessions_in(self, project: str) -> list[str]:
        state = self.stand_in
        here = [key for key, name in state.projects.items() if name == project]
        return sorted({state.sessions[key] for key in here})

    def _traces_shown(self, session: str, chat_id: str) -> list[object]:
        """Give the session's first trace, with a span of it filed for the chat."""
        state = self.stand_in
        first = next(key for key, name in state.sessions.items() if name == session)
        spans = [
            {"spanId": key}
            for key, span in state.spans.items()
            if span.trace_id.hex() == first
            and _text_of(span, "lamp.chat_id") == chat_id
        ]
        return [{"spans": _edges(spans[:1])}]

    def _answer_counts(self) -> None:
        state = self.stand_in
        with state.lock:
            traces = list(state.projects.values())
            counted = [
                {"id": own_id(name), "name": name, "traceCount": traces.count(name)}
                for name in sorted({*traces, *state.emptied})
            ]
        told = {"data": {"projects": _edges(counted)}}
        self._answer(200, json.dumps(told).encode())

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
                    trace_id = span.trace_id.hex()
                    state.sessions.setdefault(trace_id, _session_of(span))
                    state.projects.setdefault(trace_id, project)
                    state.spans.setdefault(span.span_id.hex(), span)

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
