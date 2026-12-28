"""Two made-up chats in a log, sent to a trace store as they are named and moved."""

import asyncio

from lamplighter.adapters.in_memory import InMemoryBlobStore, InMemoryTraceCursor
from lamplighter.core.trace_projector import TraceProjector
from lamplighter.ports import (
    SESSION_ATTRIBUTE,
    Failure,
    JsonObject,
    TracePlace,
    TraceSink,
    service_session_id,
    side_log_id,
)
from tests.projector_kit import ListedLog, TroubledSink
from tests.span_checks import log_spans
from tests.span_kit import MadeUpLog, MadeUpRun
from tests.trace_place_kit import ListedFolders

A, B = "sess-a", "sess-b"


class TwoChats:
    """Two made-up chats, and a projector that sends them to a sink.

    It is the sink in memory, unless a test gives another one.
    """

    def __init__(self, sink: TraceSink | None = None) -> None:
        self.log = MadeUpLog()
        self.folders = ListedFolders({"f-1": "Travel"})
        self.sink = TroubledSink()
        self.sent_to: TraceSink = sink or self.sink
        self.gone: set[str] = set()
        self.cursor = InMemoryTraceCursor()
        self.listed = ListedLog(self.log.events)
        self.projector = self.new_projector()
        for session in (A, B):
            self.turn(session, "run-1")

    def new_projector(self, per_pass: int = 200) -> TraceProjector:
        return TraceProjector(
            self.listed,
            InMemoryBlobStore(1_000_000),
            self.folders,
            self.sent_to,
            self.cursor,
            per_pass,
        )

    def turn(self, session: str, run_id: str) -> None:
        run = self.begun(session, run_id)
        run.answered()
        run.end()

    def begun(self, session: str, run_id: str) -> MadeUpRun:
        run = self.log.run(session, run_id)
        run.start()
        return run

    def helper(self, session: str, run_id: str) -> str:
        """Add a helper that a turn of the chat starts, and give its session."""
        child = f"helper-of-{session}"
        self.log.add(
            session, run_id, "tool_intent", {"sub_run": {"child": child}}, step=1
        )
        started = {"channel": "sub_run", "parent": {"session_id": session}}
        self.log.add(child, None, "session_started", started)
        self.turn(child, "helper-run")
        return child

    def copy_of_call(self, session: str, run_id: str, child: str) -> None:
        """Have the chat hold a call that started another chat's helper.

        A run made again from a step has the calls before that step.
        """
        intent: JsonObject = {"sub_run": {"child": child}}
        self.log.add(session, run_id, "tool_intent", intent, step=1)

    def name(self, session: str, **keys: str | None) -> None:
        named = {"session": session, **keys}
        self.log.add(side_log_id(session), None, "session_named", named)

    def delete(self, session: str) -> None:
        """Take the chat out of the log, and save that it was deleted."""
        self.gone.add(session)
        self._of_service("session_deleted", {"session": session, "events": 1})

    def bring_back(self, session: str) -> None:
        """Put the chat back at its places in the log, and save that it is back."""
        self.gone.discard(session)
        self._of_service("session_brought_back", {"session": session})

    def _of_service(self, kind: str, payload: JsonObject) -> None:
        self.log.add(service_session_id(), None, kind, payload)

    def show_the_log(self) -> None:
        """Have the projector's log hold all that was saved and not deleted."""
        out = {*self.gone, *map(side_log_id, self.gone)}
        self.listed.events = [e for e in self.log.events if e.session_id not in out]
        self.listed.shown = len(self.listed.events)

    def send(self, projector: TraceProjector | None = None) -> None:
        """Pass until nothing is left to send."""
        self.show_the_log()
        while True:
            done = asyncio.run((projector or self.projector).run_pass())
            assert not isinstance(done, Failure), done
            if done.events == 0:
                return

    def places(self) -> dict[str, set[TracePlace]]:
        """Give where each session's traces are held, by the session."""
        found: dict[str, set[TracePlace]] = {}
        for span in self.sink.store.held:
            session = str(span.attributes[SESSION_ATTRIBUTE])
            at = self.sink.store.places[span.trace_id]
            found.setdefault(session, set()).add(at)
        return found

    def all_held(self) -> bool:
        """Say whether every span of the log is held, and no other."""
        held = {span.span_id for span in self.sink.store.held}
        return held == {made.span.span_id for made in log_spans(self.listed.events)}
