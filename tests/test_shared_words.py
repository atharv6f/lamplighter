"""Which words of a session may go out in a search, and which are held back."""

import asyncio
import dataclasses
from dataclasses import replace

import pytest

from lamplighter.adapters import FakeNameFinder
from lamplighter.core.answered_comment import AnsweredComment, answered_payload
from lamplighter.core.private_detail import PrivateDetail
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.run_view import view_of
from lamplighter.core.shared_words import Leaving, leaving
from lamplighter.core.user_message import user_message_payload
from lamplighter.ports import (
    AboutThing,
    BlobHandle,
    Failure,
    JsonObject,
    NameFinder,
    SentLink,
    ToolCallPart,
    inbound_event_id,
    output_id,
    saved_json,
    to_plain,
)
from tests.run_history import SPEC, History, call, inbound
from tests.test_file_messages import said, text_file

EMAIL = "priya.raman@example.com"
FOUND = (PrivateDetail("email", EMAIL),)
SEARCH = call("s1", "web_search", query=f"who is {EMAIL}")
READ = call("r1", "read_file", path="notes.md")


def _leaving(
    history: History,
    made: ToolCallPart = SEARCH,
    spec: RunSpec = SPEC,
    finder: NameFinder | None = None,
) -> Leaving:
    history.step_with(made)
    view = view_of(history.events)
    assert not isinstance(view, Failure), view
    (open_call,) = view.open_calls
    events = tuple(history.events)
    return asyncio.run(leaving(open_call, events, view, spec, finder))


def _ran(history: History, made: ToolCallPart, text: str, **intent: object) -> None:
    history.step_with(made)
    saved = history.add(
        "tool_intent", {"call_id": made.id, "name": made.name, **intent}
    )
    payload = {"call_id": made.id, "text": text, "is_error": False}
    history.add("tool_result", payload, cause=saved.event_id)


def _from_outside(text: str) -> str:
    return saved_json({"from": "https://example.com", "outside_text": text})


def test_what_you_typed_may_go_out() -> None:
    assert _leaving(History().start(f"Who is {EMAIL}?")) == Leaving()


def test_what_a_file_said_is_held() -> None:
    history = History().start("Who wrote the notes?")
    _ran(history, READ, f"From {EMAIL}")
    assert _leaving(history) == Leaving(FOUND)


def test_what_a_file_you_added_said_is_held() -> None:
    history = History().start("Look at this.")
    said(history, "Who wrote it?", text_file(f"From {EMAIL}"))
    assert _leaving(history) == Leaving(FOUND)


@pytest.mark.parametrize("field", ["title", "shown"])
def test_what_a_chat_you_linked_said_is_held(field: str) -> None:
    # A street counts only when something private the model has read holds it.
    linked = SentLink("chat", "sess-b", "The trip", "Go?", outside=False, at=9)
    linked = dataclasses.replace(linked, **{field: "At 742 Alder Court, Boise"})
    asked = dataclasses.replace(inbound("m2", "Where is it?"), links=(linked,))
    history = History().start("Look at this.")
    history.add("user_message", user_message_payload(asked))
    made = call("w1", "web_search", query="food near 742 Alder Court Boise")
    street = PrivateDetail("street", "742 Alder Court")
    assert _leaving(history, made).details == (street,)


def test_what_a_page_gave_may_go_out() -> None:
    history = History().start("Find the shop.")
    page = call("f1", "web_fetch", url="https://example.com")
    _ran(history, page, _from_outside(f"Write to us:\n{EMAIL}"))
    assert _leaving(history) == Leaving()


@pytest.mark.parametrize(("source", "found"), [("web_fetch", ()), ("shell", FOUND)])
def test_the_rest_of_a_long_result_is_as_private_as_its_start(
    source: str, found: tuple[PrivateDetail, ...]
) -> None:
    whole = BlobHandle("a" * 64, 90_000, "text/plain")
    history = History().start("Look.")
    first = call("f1", source)
    history.step_with(first)
    intent = history.add("tool_intent", {"call_id": "f1", "name": source})
    cut = {"call_id": "f1", "text": "The start.", "full_output": to_plain(whole)}
    history.add("tool_result", cut, cause=intent.event_id)
    more = call("o1", "read_output", id=output_id(whole))
    _ran(history, more, f"Write to {EMAIL}", target=output_id(whole))
    assert _leaving(history) == Leaving(found)


def test_a_reply_quoted_for_a_repair_is_not_your_words() -> None:
    history = History().start("Who wrote the notes?")
    payload = history.events[-1].payload
    repair = {"attempt": 1, "verdict_seq": 9, "evidence": None}
    quoted = {**payload, "text": f"You said {EMAIL}.", "repair": repair}
    history.add("user_message", quoted, event_id=inbound_event_id("repair", "m2"))
    assert _leaving(history) == Leaving(FOUND)


def test_a_street_in_the_fact_a_message_is_about_is_held() -> None:
    history = History().start("Find a cafe.")
    fact = AboutThing("fact", "m-0123456789ab", "Home is 1820 Larkspur Lane.")
    about = {**history.events[-1].payload, "about": to_plain(fact)}
    history.add("user_message", about, event_id=inbound_event_id("mac", "m2"))
    made = call("s1", "web_search", query="cafes near 1820 larkspur lane")
    street = PrivateDetail("street", "1820 Larkspur Lane")
    assert _leaving(history, made) == Leaving((street,))


@pytest.mark.parametrize("private", ["title", "part", "answer"])
def test_a_street_in_an_answered_comment_is_held_but_not_one_you_typed(
    private: str,
) -> None:
    told = AnsweredComment(
        "c-0123456789ab", 2, "Moving", None, "Is 7 Willow Bend Road far?", "No.", False,
        False,
    )  # fmt: skip
    told = replace(told, **{private: "Home is 1820 Larkspur Lane."})
    history = History().start("Find a cafe.")
    payload = {**history.events[-1].payload, **answered_payload([told])}
    history.add("user_message", payload, event_id=inbound_event_id("mac", "m2"))
    street = PrivateDetail("street", "1820 Larkspur Lane")
    made = call("s1", "web_search", query="cafes near 1820 larkspur lane")
    assert _leaving(history, made) == Leaving((street,))
    typed = call("s1", "web_search", query="cafes near 7 willow bend road")
    assert _leaving(history, typed) == Leaving()


@pytest.mark.parametrize(
    ("site", "found"), [(None, ()), ("https://bank.example.com", FOUND)]
)
def test_what_a_reader_saw_with_your_sign_in_is_held(
    site: str | None, found: tuple[PrivateDetail, ...]
) -> None:
    history = History().start("Read my page.")
    brief: JsonObject = {"settings": {"site": site}}
    reader = call("p1", "read_pages", task="Read it.")
    _ran(history, reader, _from_outside(f"You are {EMAIL}"), sub_run=brief)
    assert _leaving(history) == Leaving(found)


def test_a_street_in_a_saved_fact_a_system_text_or_a_forwarded_message_is_held() -> (
    None
):
    street = PrivateDetail("street", "1820 Larkspur Lane")
    made = call("s1", "web_search", query="cafes near 1820 larkspur lane")
    line = f"Home is {street.text}."
    assert _leaving(History().start("Find a cafe."), made) == Leaving()

    told = dataclasses.replace(SPEC, system_texts=(line,))
    assert _leaving(History().start("Find a cafe."), made, told) == Leaving((street,))

    remembered = History().start("Find a cafe.")
    remembered.add("memory_snapshot", {"text": line})
    assert _leaving(remembered, made) == Leaving((street,))

    forwarded = History().start("Find a cafe.")
    forwarded.said(line, "m2", outside=True)
    assert _leaving(forwarded, made) == Leaving((street,))


@pytest.mark.parametrize(("ended", "held_back"), [(False, (EMAIL,)), (True, ())])
def test_a_detail_is_held_back_anew_in_the_next_run(
    ended: bool, held_back: tuple[str, ...]
) -> None:
    history = History().start("Look.")
    history.step_with(SEARCH)
    refused = {"call_id": SEARCH.id, "text": "Not run.", "is_error": True}
    history.add("tool_result", {**refused, "private_details": [EMAIL]})
    if ended:
        history.answered()
        history.start("Look again.", "m2", "run-2")
    assert _leaving(history) == Leaving(FOUND, held_back)


@pytest.mark.parametrize("written", ["raman%40example.com", "raman%2540example.com"])
@pytest.mark.parametrize(
    ("tool", "argument"),
    [("web_fetch", "url"), ("web_search", "query"), ("research_web", "task")],
)
def test_an_address_is_read_as_its_site_reads_it(
    tool: str, argument: str, written: str
) -> None:
    link = f"https://example.com/find?q=priya.{written}"
    made = call("w1", tool, **{argument: link})
    assert _leaving(History().start("Look."), made) == Leaving(FOUND)
    assert _leaving(History().start(f"Open {link}"), made) == Leaving()


@pytest.mark.parametrize(
    "written", ["priya.raman+news@example.com", "priya.raman%2Bnews%40example.com"]
)
def test_an_address_with_a_plus_sign_is_read_whole(written: str) -> None:
    made = call("w1", "web_search", query=f"https://example.com/find?q={written}")
    tagged = PrivateDetail("email", "priya.raman+news@example.com")
    assert tagged in _leaving(History().start("Look."), made).details


def test_a_street_in_the_address_of_a_map_you_were_sent_is_private() -> None:
    link = "https://maps.example.com/?q=742+Alder+Court%2C+Boise"
    history = History().start("Where do I eat?")
    _ran(history, READ, link)
    made = call("w1", "web_search", query="food near 742 Alder Court Boise")
    street = PrivateDetail("street", "742 Alder Court")
    assert _leaving(history, made).details == (street,)


NAME = PrivateDetail("name", "Grant Hollis")
NAME_SEARCH = call("s1", "web_search", query="grant hollis scam")


def test_a_full_name_that_only_a_file_gave_is_held() -> None:
    finder = FakeNameFinder("Grant Hollis")
    history = History().start("Who wrote to me?")
    _ran(history, READ, "Buy milk.\nGrant Hollis wrote.")
    assert _leaving(history, NAME_SEARCH, finder=finder) == Leaving((NAME,))
    assert finder.read == ["Grant Hollis"]


def test_a_name_in_an_answer_you_marked_is_held_but_not_one_you_typed() -> None:
    marks = {"answers": "s/1/0/asked", "picked": ["Ask Grant Hollis"]}
    for typed, held in (("Do.", Leaving((NAME,))), ("Grant Hollis?", Leaving())):
        history = History().start("Who is it?")
        payload = {**history.events[-1].payload, "text": typed, **marks}
        event_id = inbound_event_id("terminal", "m2")
        history.add("user_message", payload, event_id=event_id)
        finder = FakeNameFinder("Grant Hollis")
        assert _leaving(history, NAME_SEARCH, finder=finder) == held


@pytest.mark.parametrize("typed", [True, False])
def test_a_name_you_typed_or_a_page_gave_may_go_out(typed: bool) -> None:
    finder = FakeNameFinder("Grant Hollis")
    history = History().start("Who is Grant Hollis?" if typed else "Who is it?")
    _ran(history, READ, "Grant Hollis wrote.")
    if not typed:
        page = call("f1", "web_fetch", url="https://example.com")
        _ran(history, page, _from_outside("By Grant Hollis"))
    assert _leaving(history, NAME_SEARCH, finder=finder) == Leaving()
    assert finder.read == []


def test_a_name_in_an_address_that_is_held_is_not_named_again() -> None:
    finder = FakeNameFinder("Priya Raman")
    history = History().start("Who wrote to me?")
    _ran(history, READ, f"Priya Raman, {EMAIL}")
    assert _leaving(history, finder=finder) == Leaving(FOUND)


def test_a_finder_that_fails_is_told_of_beside_what_was_found() -> None:
    finder = FakeNameFinder()
    finder.failure = Failure("unavailable", "none", "Made up.", "made up")
    history = History().start("Who wrote to me?")
    _ran(history, READ, f"Grant Hollis, {EMAIL}")
    both = call("s1", "web_search", query=f"{EMAIL} Grant Hollis")
    found = _leaving(history, both, finder=finder)
    assert found == Leaving(FOUND, (), finder.failure)


def test_a_first_name_alone_is_not_held() -> None:
    history = History().start("Who wrote to me?")
    _ran(history, READ, "Grant Proposal")
    made = call("s1", "web_search", query="grant proposal")
    assert _leaving(history, made, finder=FakeNameFinder("Grant")) == Leaving()


def test_only_a_read_of_the_web_is_looked_at() -> None:
    mail = call("s1", "mail_search", query=f"from:{EMAIL}")
    assert _leaving(History().start("Look."), mail) == Leaving()


def test_a_researcher_is_not_looked_at_again() -> None:
    child = dataclasses.replace(SPEC, sub_run_kind="research_web")
    assert _leaving(History().start("Look."), spec=child) == Leaving()
