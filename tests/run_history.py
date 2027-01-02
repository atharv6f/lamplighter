"""Builds the saved events of a session by hand, for tests of the pure functions."""

import dataclasses
from typing import Any, cast

from lamplighter.core import (
    CLAIMS_REF,
    ContextSettings,
    NamedModel,
    Prices,
    Reply,
    Route,
)
from lamplighter.core.check_step import verdict_payload
from lamplighter.core.claim_check import claim_check
from lamplighter.core.event_types import READ_VERSION
from lamplighter.core.policy import Rule
from lamplighter.core.run_spec import RunSpec
from lamplighter.ports import (
    ErrorEvent,
    Event,
    Failure,
    ImagePart,
    Inbound,
    InboxEntry,
    JobResult,
    JsonObject,
    Message,
    NewEvent,
    Part,
    Sender,
    StopEvent,
    StopReason,
    TextPart,
    ToolCallPart,
    ToolEntry,
    Usage,
    event_id_for,
    inbound_event_id,
    to_plain,
)
from tests.fake_clock import FakeClock
from tests.model_samples import PROFILE
from tests.stub_tools import StubTools

AT = "2026-11-26T07:35:12.345Z"
SESSION = "sess-a"
CONFIG = "c" * 64
# How a run saves the claim check that judges it.
CLAIMS_CHECK = {"name": CLAIMS_REF.name, "hash": CLAIMS_REF.hash}
PORTABLE = "p" * 64
REVISION = "unknown"
WALL = {"adapter": "fake"}
PRICES = Prices(
    input_uncached=4_000_000,
    cache_read=200_000,
    cache_write=5_000_000,
    output=20_000_000,
)
# The context settings of lamplighter.toml, with a made-up own folder.
CONTEXT = ContextSettings(
    own_dir="/made-up/own",
    max_prompt_tokens=100_000,
    keep_recent_permille=250,
    after_reduction_permille=500,
    result_permille=250,
    pinned_user_permille=125,
    summary_max_output=8_000,
    estimate_bytes_per_token=2,
    max_instructions_tokens=4_000,
    max_skills_index_tokens=2_000,
)
# The kits' table: one allow rule for each class, so a kit's call never
# asks unless a test means it to.
ALLOW_ALL = tuple(
    Rule(f"allow_{action_class}", "allow", action_class=action_class)
    for action_class in (
        "read",
        "reversible_write",
        "compensable",
        "irreversible",
        "external_message",
    )
)
# The made-up work folder, and the paths no change may touch.
WORK_DIR = "/made-up/work"
PROTECTED = ("/made-up/settings", "/made-up/checkout", "/made-up/store")
# The one model entry of the made-up settings, and its route.
MODEL_NAME = "made-up"
MAX_RECORD_BYTES = 200_000
SPEC = RunSpec(
    config_id=CONFIG,
    portable_config_id=PORTABLE,
    code_revision=REVISION,
    models=(NamedModel(MODEL_NAME, PROFILE, PRICES),),
    routes=(Route("default", "always", (MODEL_NAME,)),),
    kept_here=False,
    system_texts=("You are a made-up helper.",),
    skills=(),
    context=CONTEXT,
    max_steps=40,
    max_seconds=1_200,
    max_tokens=1_000_000,
    max_micro_dollars=1_000_000,
    model_max_output=1_000,
    model_deadline_ms=600_000,
    model_retries=2,
    cancel_bound_ms=800,
    ladder_share_permille=500,
    wall=WALL,
    rules=ALLOW_ALL,
    approval_ms=1_800_000,
    protected=PROTECTED,
    work_dir=WORK_DIR,
    kind="chat",
    memory=None,
    tool_descriptions=(),
    max_record_bytes=MAX_RECORD_BYTES,
    check=CLAIMS_REF,
    max_repairs=0,
    wake=None,
)
TOOLS: dict[str, ToolEntry] = {
    entry.spec.name: entry for entry in StubTools(FakeClock()).list_tools()
}


def call(call_id: str = "call_a", name: str = "wait", **arguments: Any) -> ToolCallPart:
    return ToolCallPart(id=call_id, name=name, arguments=arguments or {"seconds": 1})


def unparsed(call_id: str = "call_a", name: str = "wait") -> ToolCallPart:
    return ToolCallPart(
        id=call_id,
        name=name,
        arguments=None,
        raw_arguments='{"seconds": ',
        parse_error="not JSON: Expecting value",
    )


def inbound(native_id: str, text: str = "Hello.", session: str = SESSION) -> Inbound:
    return Inbound(
        channel="terminal",
        native_id=native_id,
        conversation=session,
        sender=Sender(id="local", verified=True),
        kind="message",
        text=text,
        sent_at=AT,
        received_at=AT,
    )


def changed(native_id: str, text: str, of: str, session: str = SESSION) -> Inbound:
    """Give a message you changed, sent in place of the one named `of`."""
    replaces = inbound_event_id("terminal", of)
    return dataclasses.replace(inbound(native_id, text, session), replaces=replaces)


def open_run(call: ToolCallPart, kept_here: bool) -> list[NewEvent]:
    """Give the events of a run cut off as its model asked for a call."""
    history = History().start(kept_here=kept_here)
    history.chose()
    history.step_with(call)
    # A log gives every event its id but a message's, which comes with it.
    return [
        NewEvent(
            e.type,
            e.v,
            e.payload,
            e.at,
            e.run_id,
            e.step,
            event_id=e.event_id if e.type == "user_message" else None,
        )
        for e in history.events
    ]


def stop(native_id: str, session: str = SESSION) -> Inbound:
    return Inbound(
        channel="terminal",
        native_id=native_id,
        conversation=session,
        sender=Sender(id="local", verified=True),
        kind="command",
        text="stop",
        sent_at=AT,
        received_at=AT,
        command="stop",
    )


def row(inbox_id: int, made: Inbound) -> InboxEntry:
    return InboxEntry(inbox_id=inbox_id, inbound=made)


def reply_payload(
    parts: tuple[Part, ...],
    reason: StopReason,
    usage: Usage | None,
    cost: int | None,
    error: Failure | None,
) -> dict[str, Any]:
    """Give a reply as a `model_response` saves it, with its cost when one is given."""
    end: StopEvent | ErrorEvent = (
        StopEvent(reason=reason, provider_reason=reason, model_reported=None, skipped=0)
        if error is None
        else ErrorEvent(failure=error, model_reported=None, skipped=0)
    )
    made = Reply(Message(role="assistant", parts=parts), usage, end)
    payload = cast(dict[str, Any], to_plain(made))
    if cost is not None:
        payload["cost_micro_dollars"] = cost
    return payload


class History:
    """The events of one session, added one at a time in the loop's shapes."""

    def __init__(self, session: str = SESSION) -> None:
        self.session = session
        self.events: list[Event] = []
        self.run_id: str | None = None
        self.step: int | None = None

    def add(
        self,
        kind: str,
        payload: Any,
        duration_ms: int | None = None,
        event_id: str | None = None,
        cause: str | None = None,
    ) -> Event:
        seq = len(self.events) + 1
        made = Event(
            session_id=self.session,
            seq=seq,
            pos=seq,
            event_id=event_id or event_id_for(self.session, seq),
            type=kind,
            v=READ_VERSION.get(kind, 1),
            payload=cast(JsonObject, payload),
            at=AT,
            run_id=None if kind == "session_started" else self.run_id,
            step=self.step,
            duration_ms=duration_ms,
            cause=cause,
        )
        self.events.append(made)
        return made

    def start(
        self,
        text: str = "Hello.",
        native_id: str = "m1",
        run_id: str = "run-1",
        config_id: str = CONFIG,
        kept_here: bool = False,
        portable_config_id: str = PORTABLE,
        trigger: str = "message",
        attempt: int = 0,
        on_this_mac: bool = False,
        replaces: str | None = None,
        code_revision: str | None = None,
    ) -> "History":
        if not self.events:
            self.add("session_started", {"channel": "terminal", "conversation": "s"})
        self.run_id, self.step = run_id, None
        started = {
            "config_id": config_id,
            "portable_config_id": portable_config_id,
            "trigger": trigger,
            "attempt": attempt,
            "kept_here": kept_here,
            "check": CLAIMS_CHECK,
        }
        if on_this_mac:
            started["on_this_mac"] = True
        if code_revision is not None:
            # A timeline shows only a run that says which code it ran on.
            started["code_revision"] = code_revision
        self.add("run_started", started)
        self.said(text, native_id, replaces=replaces)
        return self

    def said(
        self,
        text: str,
        native_id: str,
        outside: bool = False,
        replaces: str | None = None,
    ) -> Event:
        payload: dict[str, Any] = {
            "text": text,
            "outside": outside,
            "sent_at": AT,
            "received_at": AT,
            "job_id": None,
            "repair": None,
        }
        if replaces is not None:
            payload["replaces"] = inbound_event_id("terminal", replaces)
        return self.add(
            "user_message",
            payload,
            event_id=inbound_event_id("terminal", native_id),
        )

    def chose(
        self,
        model: str = MODEL_NAME,
        position: int = 0,
        reason: str = "start",
        route_id: str = "default",
    ) -> Event:
        """Save the run's choice of model, as the route step writes it."""
        return self.add(
            "route_decided",
            {
                "route_id": route_id,
                "model": model,
                "position": position,
                "reason": reason,
                "kept_here": False,
                "size": None,
                "health": {},
            },
        )

    def request(self) -> Event:
        self.step = (self.step or 0) + 1
        return self.add("model_request", {"deadline_ms": 600_000})

    def reply(
        self,
        *parts: Part,
        reason: StopReason = "end",
        usage: Usage | None = None,
        cost: int | None = None,
        duration_ms: int = 1_000,
        error: Failure | None = None,
    ) -> Event:
        payload = reply_payload(parts, reason, usage, cost, error)
        return self.add("model_response", payload, duration_ms=duration_ms)

    def summary_asked(self, cut: int, estimate: int = 1) -> Event:
        """Save a summary request, as the context step writes it before its call."""
        self.step = (self.step or 0) + 1
        payload: dict[str, Any] = {
            "cut": cut,
            "deadline_ms": 600_000,
            "model_name": MODEL_NAME,
            "model": PROFILE.model,
            "provider": PROFILE.adapter,
            "size_bytes": 1,
            "estimate": estimate,
            "blobs": [],
        }
        return self.add("compaction_request", payload)

    def summarized(
        self,
        cut: int,
        *parts: Part,
        reason: StopReason = "end",
        usage: Usage | None = None,
        cost: int | None = None,
        duration_ms: int = 1_000,
        error: Failure | None = None,
    ) -> Event:
        """Save a summary request and its reply, by default a summary of one text."""
        asked = self.summary_asked(cut)
        shown = parts or (TextPart("A made-up summary."),)
        payload = {**reply_payload(shown, reason, usage, cost, error), "cut": cut}
        return self.add(
            "compaction", payload, duration_ms=duration_ms, cause=asked.event_id
        )

    def trimmed(self, upto: int) -> Event:
        return self.add("context_trimmed", {"upto": upto, "blobs": []})

    def too_large(self, estimate: int, limit: int) -> Event:
        payload = {"model_name": MODEL_NAME, "estimate": estimate, "limit": limit}
        return self.add("context_too_large", payload)

    def step_with(self, *parts: Part, reason: StopReason = "tool_calls") -> Event:
        self.request()
        return self.reply(*parts, reason=reason)

    def intent(
        self,
        made: ToolCallPart,
        action_class: str | None = None,
        target: str = "notes.txt",
    ) -> Event:
        """Save an intent. With no class it is one that older code wrote."""
        payload: dict[str, Any] = {"call_id": made.id, "name": made.name}
        if action_class is not None:
            payload["action_class"] = action_class
            payload["target"] = target
        return self.add("tool_intent", payload)

    def result(
        self,
        made: ToolCallPart,
        text: str = "Waited 1 seconds.",
        duration_ms: int | None = 10,
        harness: str | None = None,
        images: tuple[ImagePart, ...] = (),
    ) -> Event:
        payload: dict[str, Any] = {"call_id": made.id, "text": text, "is_error": False}
        if images:
            payload["images"] = [to_plain(image) for image in images]
        if harness is not None:
            payload["harness"] = harness
            payload["is_error"] = True
        return self.add("tool_result", payload, duration_ms=duration_ms)

    def ran(self, made: ToolCallPart, text: str = "Waited 1 seconds.") -> None:
        self.intent(made)
        self.result(made, text)

    def checked(self, attempt: int = 0) -> Event:
        """Save the verdict of the claim check on a run that changed nothing."""
        verdict = claim_check(
            JobResult(self.session, self.run_id or "", "", (), (), None, attempt)
        )
        return self.add("check_verdict", verdict_payload(verdict, attempt, None))

    def ready(
        self,
        text: str = "Done.",
        reason: str = "done",
        detail: str = "",
        held: bool = False,
        repair: bool = False,
    ) -> Event:
        kind = "reply" if reason == "done" else "notice"
        return self.add(
            "reply_ready",
            {
                "text": text,
                "kind": kind,
                "run_reason": reason,
                "run_detail": detail,
                "held": held,
                "repair": repair,
                "own_text": text if repair else None,
                "footer": None,
                "differs": False,
            },
        )

    def end(self, reason: str = "done", detail: str = "") -> Event:
        made = self.add("run_end", {"reason": reason, "detail": detail})
        self.run_id, self.step = None, None
        return made

    def answered(self, text: str = "Done.") -> None:
        """A whole run that ends with a final text."""
        self.request()
        self.reply(TextPart(text=text))
        self.checked()
        self.ready(text)
        self.end()
