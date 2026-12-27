"""The forms of a secret are found and replaced in a text, in JSON and in bytes."""

import asyncio
import base64
import dataclasses
import io
import json
import logging
import random
import string
import sys
import urllib.parse
from collections.abc import Sequence

import pytest

from lamplighter.adapters.in_memory import (
    InMemoryBlobStore,
    InMemoryEffectLedger,
    InMemoryEventLog,
    InMemoryMemoryStore,
    InMemoryTraceSink,
)
from lamplighter.adapters.redacting import (
    RedactingBlobStore,
    RedactingEffectLedger,
    RedactingEventLog,
    RedactingMemoryStore,
    RedactingTraceSink,
    Redaction,
    ScrubbingFormatter,
    scrubbing_excepthook,
)
from lamplighter.app.main import guarded, secret_rule
from lamplighter.core import UPCASTERS, secret_shape
from lamplighter.ports import (
    Action,
    Begun,
    ByYou,
    EffectResult,
    Failure,
    JsonObject,
    Message,
    ModelContent,
    NewEvent,
    Outcome,
    Secret,
    Span,
    SpanEvent,
    TextContent,
    TextPart,
    ToolResultPart,
    ToolSpec,
    TracePlace,
    to_plain,
)
from tests.fake_clock import FakeClock
from tests.memory_kit import LATER, YOU, changes_of, item
from tests.run_history import AT
from tests.store_samples import action
from tests.trace_place_kit import PLACE

_RNG = random.Random(4)
# Made up, with the letters a key of today has, so its JSON and URL forms
# are the value itself.
MARKER = "made-up-key-" + "".join(
    _RNG.choice(string.ascii_letters + string.digits + "-_") for _ in range(80)
)
PLACEHOLDER = "<secret anthropic>"


class Hits:
    """Records each call of `on_hit`."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []

    def __call__(self, store: str, name: str) -> None:
        self.calls.append((store, name))


def redaction(value: str = MARKER) -> tuple[Redaction, Hits]:
    hits = Hits()
    return Redaction((Secret("anthropic", value),), hits), hits


def b64_forms(value: str) -> list[str]:
    raw = value.encode()
    return [
        base64.b64encode(prefix + raw + suffix).decode()
        for prefix in (b"", b"a", b"ab")
        for suffix in (b"", b"z", b"zz")
    ]


def test_each_form_is_found_at_each_offset_in_a_text() -> None:
    scrub, hits = redaction()
    wrapped = [
        *(prefix + MARKER + "tail" for prefix in ("", "a", "ab", "abc")),
        *b64_forms(MARKER),
        MARKER.encode().hex(),
        "x" + MARKER.encode().hex().upper() + "y",
    ]
    for text in wrapped:
        hits.calls.clear()
        out = scrub.text("event log", text)
        assert MARKER not in out and PLACEHOLDER in out, text
        assert hits.calls == [("event log", "anthropic")], text


def test_a_value_that_json_and_a_url_write_otherwise_is_found_in_those_forms() -> None:
    value = 'made-up/"value" with é and a long tail of letters 0123456789'
    scrub, _ = redaction(value)
    for text in (
        json.dumps({"k": value}),
        "q=" + urllib.parse.quote(value, safe="") + "&",
        *b64_forms(value),
    ):
        out = scrub.text("inbox", text)
        assert PLACEHOLDER in out, text


def test_a_clean_text_is_the_same_object_and_calls_nothing() -> None:
    scrub, hits = redaction()
    text = "".join(["nothing ", "secret ", "here"])
    assert scrub.text("inbox", text) is text
    data = b"nothing secret here"
    assert scrub.data("blob store", data) is data
    value: JsonObject = {"a": ["b", {"c": 1, "d": None}], "e": True}
    assert scrub.json("event log", value) is value
    assert hits.calls == []


def test_each_form_found_calls_on_hit_once_per_value() -> None:
    scrub, hits = redaction()
    text = f"{MARKER} {MARKER} {MARKER.encode().hex()}"
    assert scrub.text("event log", text) == f"{PLACEHOLDER} {PLACEHOLDER} {PLACEHOLDER}"
    # Two forms in one value: two calls, however often each is there.
    assert hits.calls == [("event log", "anthropic")] * 2


def test_json_is_scrubbed_in_every_text_keys_included() -> None:
    scrub, hits = redaction()
    value: JsonObject = {
        "args": {"command": f"echo {MARKER}", MARKER: [1, f"x{MARKER}"]},
        "kept": ["same", 2],
    }
    out = scrub.json("effect ledger", value)
    assert out == {
        "args": {"command": f"echo {PLACEHOLDER}", PLACEHOLDER: [1, f"x{PLACEHOLDER}"]},
        "kept": ["same", 2],
    }
    assert not isinstance(out, Failure)
    # A part with no hit is the same object.
    assert out["kept"] is value["kept"]
    assert hits.calls == [("effect ledger", "anthropic")]


def test_two_keys_that_become_one_are_refused() -> None:
    scrub, hits = redaction()
    value: JsonObject = {f"{MARKER}": 1, PLACEHOLDER: 2}
    found = scrub.json("event log", value)
    assert isinstance(found, Failure) and found.kind == "invalid_input"
    assert MARKER not in found.message
    assert hits.calls == []


def test_bytes_are_scrubbed_and_has_hit_only_says() -> None:
    scrub, hits = redaction()
    data = b"\x00\xff" + MARKER.encode() + b"\n"
    assert scrub.has_hit(data) and not scrub.has_hit(b"clean")
    assert hits.calls == []
    assert scrub.data("blob store", data) == b"\x00\xff" + PLACEHOLDER.encode() + b"\n"
    assert hits.calls == [("blob store", "anthropic")]


def test_an_undo_copy_with_a_hit_is_refused_and_nothing_is_saved() -> None:
    scrub, _ = redaction()
    inner = InMemoryBlobStore(100_000)
    blobs = RedactingBlobStore(inner, scrub)
    data = b"line one\n" + MARKER.encode() + b"\n"
    refused = asyncio.run(blobs.put(data, "application/octet-stream"))
    assert isinstance(refused, Failure) and refused.kind == "invalid_input"
    assert refused.message == (
        "This file holds a secret's value, so no undo copy is kept."
    )
    assert inner.by_hash == {}
    saved = asyncio.run(blobs.put(data, "text/plain"))
    assert not isinstance(saved, Failure)
    got = asyncio.run(inner.get(saved))
    assert got == b"line one\n" + PLACEHOLDER.encode() + b"\n"


def test_a_memory_whose_text_or_quote_holds_a_secret_is_refused() -> None:
    scrub, _ = redaction()
    inner = InMemoryMemoryStore()
    memory = RedactingMemoryStore(inner, scrub)
    for words in (item(text=f"The key is {MARKER}."), item(quote=f"it is {MARKER}")):
        refused = asyncio.run(memory.put(words, YOU))
        assert isinstance(refused, Failure) and refused.kind == "invalid_input"
        assert refused.message == (
            "This memory holds a secret's value, so it is not saved."
        )
    assert inner.by_id == {}


def test_a_memory_change_is_scanned_only_when_its_words_change() -> None:
    scrub, _ = redaction()
    inner = InMemoryMemoryStore()
    memory = RedactingMemoryStore(inner, scrub)
    # A secret added to the store after the fact was saved.
    held = item(text=f"The key is {MARKER}.")
    assert asyncio.run(inner.put(held, YOU)) is None
    gone = item(text=held.text, status="forgotten", reason="forgotten: wrong")
    assert asyncio.run(memory.change(held, gone, YOU)) is None
    plain = item("m-0000000000aa")
    assert asyncio.run(memory.put(plain, YOU)) is None
    worse = dataclasses.replace(plain, quote=f"it is {MARKER}")
    refused = asyncio.run(memory.change(plain, worse, YOU))
    assert isinstance(refused, Failure) and refused.kind == "invalid_input"
    assert asyncio.run(inner.get(plain.id)) == plain


def test_a_secret_in_the_name_of_who_made_a_change_is_scrubbed() -> None:
    scrub, _ = redaction()
    inner = InMemoryMemoryStore()
    memory = RedactingMemoryStore(inner, scrub)
    before, after = item(), item(confirmed_at=LATER)
    named = ByYou(f"app {MARKER}")
    assert asyncio.run(memory.put(before, named)) is None
    assert asyncio.run(memory.change(before, after, named)) is None
    changes = changes_of(asyncio.run(inner.changes(before.id)))
    assert [change.by for change in changes] == [ByYou(f"app {PLACEHOLDER}")] * 2


def test_the_memory_secret_rule_names_a_secret_in_use_before_a_shape() -> None:
    scrub, hits = redaction()
    looks_secret = secret_rule(scrub)
    shaped = "The wifi password is hunter22"
    assert secret_shape(shaped) is not None
    assert looks_secret(f"{shaped} and {MARKER}") == "known_secret"
    assert looks_secret(shaped) == secret_shape(shaped)
    assert looks_secret("Sam likes jazz.") is None
    assert hits.calls == []


def test_the_repr_names_the_secrets_only() -> None:
    scrub, _ = redaction()
    assert repr(scrub) == "Redaction(anthropic)"
    # Its forms are in slots, so no `vars` shows them.
    with pytest.raises(TypeError):
        vars(scrub)


def test_a_short_cut_of_base64_is_dropped() -> None:
    # Eight bytes give cuts shorter than 16 characters, so only the value
    # and its hex are looked for.
    scrub, _ = redaction("made-up8")
    text = base64.b64encode(b"made-up8").decode()
    assert scrub.text("inbox", text) == text
    assert scrub.text("inbox", "made-up8") == PLACEHOLDER


def test_base64_with_random_bytes_around_the_value_is_always_found() -> None:
    scrub, _ = redaction()
    rng = random.Random(11)
    missed = 0
    for _ in range(3000):
        before = bytes(rng.randrange(256) for _ in range(rng.randrange(0, 9)))
        after = bytes(rng.randrange(256) for _ in range(rng.randrange(0, 9)))
        text = base64.b64encode(before + MARKER.encode() + after).decode()
        missed += PLACEHOLDER not in scrub.text("inbox", text)
    assert missed == 0


def test_an_event_saved_past_the_scrub_is_read_back_scrubbed() -> None:
    # As an event saved before the scrub was built: read and tail both give
    # it scrubbed.
    scrub, hits = redaction()
    inner = InMemoryEventLog(UPCASTERS, 100_000)
    clean = NewEvent(type="made_up", v=1, payload={"text": "clean"}, at=AT)
    held = NewEvent(type="made_up", v=1, payload={"text": f"key {MARKER}"}, at=AT)
    assert asyncio.run(inner.append("sess-a", [clean, held], 0)) == 2
    log = RedactingEventLog(inner, scrub)
    for events in (
        asyncio.run(log.read("sess-a", 0)),
        asyncio.run(log.tail(0, 10)),
    ):
        assert not isinstance(events, Failure), events
        assert [e.payload for e in events] == [
            {"text": "clean"},
            {"text": f"key {PLACEHOLDER}"},
        ]
    assert hits.calls == [("event log", "anthropic")] * 2


def scrubbing_handler(scrub: Redaction) -> tuple[logging.Handler, io.StringIO]:
    written = io.StringIO()
    handler = logging.StreamHandler(written)
    handler.setFormatter(ScrubbingFormatter(logging.Formatter(), scrub, "log"))
    return handler, written


def test_the_formatter_scrubs_a_record_from_a_child_logger_and_its_traceback() -> None:
    scrub, hits = redaction()
    handler, written = scrubbing_handler(scrub)
    root = logging.getLogger()
    root.addHandler(handler)
    try:
        logging.getLogger("made_up.child").warning("sent %s", MARKER)
        try:
            raise ValueError(f"bad key {MARKER}")
        except ValueError:
            logging.getLogger("made_up.other").exception("it failed")
    finally:
        root.removeHandler(handler)
    text = written.getvalue()
    assert MARKER not in text
    assert f"sent {PLACEHOLDER}" in text
    assert f"ValueError: bad key {PLACEHOLDER}" in text
    assert hits.calls == [("log", "anthropic")] * 2


def test_the_excepthook_prints_the_traceback_scrubbed(
    capsys: pytest.CaptureFixture[str],
) -> None:
    scrub, hits = redaction()
    hook = scrubbing_excepthook(scrub, "traceback")
    try:
        raise RuntimeError(f"made-up failure {MARKER}")
    except RuntimeError as error:
        hook(type(error), error, error.__traceback__)
    err = capsys.readouterr().err
    assert MARKER not in err
    assert f"RuntimeError: made-up failure {PLACEHOLDER}" in err
    assert "Traceback (most recent call last)" in err
    assert hits.calls == [("traceback", "anthropic")]
    assert sys.excepthook is not hook


def test_a_guarded_start_scrubs_a_traceback_no_code_caught(
    capsys: pytest.CaptureFixture[str],
) -> None:
    guarded(Secret("anthropic", MARKER))
    try:
        raise RuntimeError(f"made-up failure {MARKER}")
    except RuntimeError as error:
        sys.excepthook(type(error), error, error.__traceback__)
    err = capsys.readouterr().err
    assert MARKER not in err
    assert f"RuntimeError: made-up failure {PLACEHOLDER}" in err
    assert "[A secret's value (anthropic) reached the traceback" in err


class SeenLedger(InMemoryEffectLedger):
    """The ledger in memory, noting every value it was given to save."""

    def __init__(self) -> None:
        super().__init__(FakeClock(), 100_000)
        self.begun: list[tuple[Action, JsonObject | None, JsonObject | None]] = []
        self.finished: list[EffectResult] = []
        self.resolved: list[Outcome] = []

    async def begin(
        self, action: Action, probe: JsonObject | None, undo: JsonObject | None
    ) -> Begun | Failure:
        self.begun.append((action, probe, undo))
        return await super().begin(action, probe, undo)

    async def finish(self, effect_id: int, result: EffectResult) -> None | Failure:
        self.finished.append(result)
        return await super().finish(effect_id, result)

    async def resolve(self, effect_id: int, outcome: Outcome) -> None | Failure:
        self.resolved.append(outcome)
        return await super().resolve(effect_id, outcome)


def test_the_ledger_scrubs_each_text_an_effect_saves() -> None:
    scrub, _ = redaction()
    inner = SeenLedger()
    ledger = RedactingEffectLedger(inner, scrub)
    made = dataclasses.replace(
        action(), args={"path": "notes.txt", "text": MARKER}, target=f"file:{MARKER}"
    )
    begun = asyncio.run(ledger.begin(made, {"probe": MARKER}, {"undo": MARKER}))
    assert not isinstance(begun, Failure)
    # The same action again is the same row, since both are scrubbed alike.
    again = asyncio.run(ledger.begin(made, None, None))
    assert not isinstance(again, Failure) and not again.is_new
    effect_id = begun.effect.effect_id
    unknown = EffectResult("unknown", {"said": MARKER}, {"undo": MARKER}, MARKER)
    assert asyncio.run(ledger.finish(effect_id, unknown)) is None
    settled = Outcome(happened=True, settled_by="user", evidence={"note": MARKER})
    assert asyncio.run(ledger.resolve(effect_id, settled)) is None
    given = (inner.begun, inner.finished, inner.resolved)
    assert [len(each) for each in given] == [2, 1, 1]
    assert MARKER not in repr(given)
    saved, _, _ = inner.begun[0]
    assert saved.args["text"] == PLACEHOLDER
    assert saved.target == f"file:{PLACEHOLDER}"


def test_a_clean_effect_is_saved_as_it_was_given() -> None:
    scrub, hits = redaction()
    inner = SeenLedger()
    ledger = RedactingEffectLedger(inner, scrub)
    made = action()
    begun = asyncio.run(ledger.begin(made, None, None))
    assert not isinstance(begun, Failure)
    done = EffectResult("done", {"bytes": 3})
    assert asyncio.run(ledger.finish(begun.effect.effect_id, done)) is None
    assert inner.begun[0][0] is made and inner.finished[0] is done
    assert hits.calls == []


# Made up, in the forms of a bot's token and a ping URL.
TOKEN = "123456789:" + "".join(_RNG.choice(string.ascii_letters) for _ in range(35))
PING = "https://hc-ping.com/" + "".join(
    _RNG.choice("0123456789abcdef") for _ in range(32)
)


def test_the_secret_part_of_a_token_and_of_a_ping_url_is_a_form_of_its_own() -> None:
    hits = Hits()
    scrub = Redaction((Secret("telegram", TOKEN), Secret("heartbeat", PING)), hits)
    after_colon = TOKEN.partition(":")[2]
    last_part = PING.rpartition("/")[2]
    assert scrub.text("log", f"a {after_colon} b") == "a <secret telegram> b"
    assert scrub.text("log", f"a {last_part} b") == "a <secret heartbeat> b"
    encoded = base64.b64encode(last_part.encode()).decode()
    assert last_part not in scrub.text("log", urllib.parse.quote(last_part))
    assert encoded[2:-2] not in scrub.text("log", encoded)
    # The number before the colon is not secret, and the host is not.
    assert scrub.text("log", "123456789 hc-ping.com") == "123456789 hc-ping.com"


def test_a_short_part_after_a_colon_is_not_a_form() -> None:
    scrub = Redaction(
        (Secret("anthropic", "made-up-key-of-a-good-length:short"),), Hits()
    )
    assert scrub.text("log", "short") == "short"


def test_a_secret_added_after_the_start_is_scrubbed_in_each_form() -> None:
    scrub, hits = redaction()
    token = "made-up-token-" + MARKER[12:40]
    scrub.add(Secret("connector_notes_access", token))
    for text in (token, token.encode().hex(), *b64_forms(token)):
        hits.calls.clear()
        out = scrub.text("event log", text)
        assert token not in out and "<secret connector_notes_access>" in out, text
        assert hits.calls == [("event log", "connector_notes_access")], text
    assert scrub.text("event log", MARKER) == PLACEHOLDER
    assert "connector_notes_access" in repr(scrub)


def test_a_secret_added_twice_is_one_form() -> None:
    scrub, hits = redaction()
    scrub.add(Secret("again", MARKER))
    assert scrub.text("event log", MARKER) == PLACEHOLDER
    assert hits.calls == [("event log", "anthropic")]


def test_an_added_secret_that_holds_another_is_replaced_whole() -> None:
    scrub, _ = redaction()
    longer = MARKER + "-and-a-made-up-tail"
    scrub.add(Secret("longer", longer))
    assert scrub.text("event log", f"[{longer}]") == "[<secret longer>]"


def test_every_text_of_a_span_is_scrubbed_before_it_is_sent() -> None:
    said = f"The key is {MARKER}."
    message = Message("user", (TextPart(said), ToolResultPart("c1", said, False)))
    tool = ToolSpec("note", said, {"title": said})
    span = Span(
        trace_id="a" * 32,
        span_id="b" * 16,
        parent_id=None,
        name=said,
        kind="model",
        start_ms=1,
        duration_ms=1,
        error=None,
        attributes={"lamp.step": 1, "lamp.odd": [said]},
        events=(SpanEvent(said, 1, {"lamp.odd": said}),),
        content=ModelContent((said,), (message,), (tool,), message, said),
        at_a_glance={"ended": said},
    )
    clean = dataclasses.replace(
        span,
        name="step 1",
        attributes={},
        events=(),
        content=TextContent("In.", None),
        at_a_glance={},
    )
    scrub, hits = redaction()
    kept = InMemoryTraceSink()

    async def send() -> None:
        sink = RedactingTraceSink(kept, scrub)
        other = dataclasses.replace(clean, span_id="c" * 16)
        assert await sink.export([span], PLACE) is None
        assert await sink.export([other], PLACE) is None

    asyncio.run(send())

    sent, untouched = kept.held
    everything = json.dumps(to_plain(sent))
    assert MARKER not in everything
    # Each of the thirteen places the span held it, now with the placeholder.
    assert everything.count(f"The key is {PLACEHOLDER}.") == 13
    assert hits.calls == [("trace store", "anthropic")]
    assert untouched == dataclasses.replace(clean, span_id="c" * 16)


def test_the_place_of_a_chat_is_scrubbed_before_it_is_sent() -> None:
    said = f"The key is {MARKER}."
    place = TracePlace("sess-a", title=said, folder=said)
    given: list[TracePlace] = []

    class Noted(InMemoryTraceSink):
        async def export(
            self, spans: Sequence[Span], place: TracePlace
        ) -> Failure | None:
            given.append(place)

        async def clear_other_places(
            self, trace_ids: Sequence[str], place: TracePlace
        ) -> Failure | None:
            given.append(place)

    async def send() -> None:
        sink = RedactingTraceSink(Noted(), redaction()[0])
        assert await sink.export([], place) is None
        assert await sink.clear_other_places(["a" * 32], place) is None

    asyncio.run(send())

    clean = f"The key is {PLACEHOLDER}."
    # Both say one place, or what is sent would never be where it was cleared to.
    assert given == [TracePlace("sess-a", title=clean, folder=clean)] * 2
