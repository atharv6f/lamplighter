"""You link a chat, a saved fact or a job in a message, through the acts that send."""

import base64
from dataclasses import replace
from pathlib import Path
from typing import Any, cast

import pytest

from lamplighter.app.link import ACTS
from lamplighter.app.link.files import file_add
from lamplighter.app.link.linked import GONE, ITSELF, NOT_A_LINK, PRIVATE_THING
from lamplighter.core.chat_turns import in_full, turns_of
from lamplighter.core.session_files import MOST_SHOWN_CHARS
from lamplighter.core.user_message import user_message_payload
from lamplighter.ports import (
    Failure,
    Inbound,
    NewerTurns,
    SentLink,
    inbound_event_id,
)
from lamplighter.ports import owner_records as records
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_link import Refusal
from tests.link.chat_kit import CLIENT, ChatBench, chat_bench, run
from tests.link.linked_kit import (
    LINK,
    TRIP,
    answered,
    artifact_made,
    go_on,
    link_bench,
    set_up,
)
from tests.memory_kit import by_command
from tests.run_history import inbound
from tests.schedule_kit import job

HERE = "sess-here"
FACT_ID = "m-0123456789ab"
FACT_LINK = f"lamplighter://fact/{FACT_ID}"
JOB_LINK = "lamplighter://job/prices"
WORDS = "Tea is green.\nMilk is oat."


@pytest.fixture
def bench(tmp_path: Path) -> ChatBench:
    """Give two chats: one here with one turn, and one on a trip with two."""
    made = link_bench(chat_bench(tmp_path), by_command(FACT_ID, WORDS))
    answered(made, HERE, "Hello.", "Hi.")
    answered(made, TRIP, "Where to?", "Porto.")
    answered(made, TRIP, "When?", "In May.")
    return made


def _send(bench: ChatBench, *links: str, **more: Any) -> object:
    params = records.SessionSendParams(
        session=HERE, text="And now?", links=links, request_id="req-1", **more
    )
    return run(bench.runner(ACTS).run("session.send", params, CLIENT))


def _start(bench: ChatBench, *links: str, private: bool = False) -> object:
    params = records.SessionStartParams(
        text="And now?", private=private, links=links, request_id="req-1"
    )
    return run(bench.runner(ACTS).run("session.start", params, CLIENT))


def _row(bench: ChatBench, answer: object) -> Inbound:
    assert isinstance(answer, dict), answer
    pending = run(bench.inbox.pending())
    assert not isinstance(pending, Failure), pending
    (entry,) = pending
    return entry.inbound


def _refused(bench: ChatBench, found: object, reason: str, text: str) -> None:
    assert isinstance(found, Refusal), found
    assert (found.reason, found.message.text) == (reason, text)
    assert bench.rows() == []


def test_a_linked_chat_is_saved_with_all_its_turns(bench: ChatBench) -> None:
    (link,) = _row(bench, _send(bench, LINK)).links
    events = bench.events(TRIP)
    turns = turns_of(events)
    assert link == SentLink(
        kind="chat",
        id=TRIP,
        title="Where to?",
        shown="".join(map(in_full, turns)),
        outside=False,
        at=events[-1].seq,
        turns=2,
        full_from=None,
    )
    assert "User: Where to?\nYou: Porto." in link.shown


def test_a_linked_fact_is_saved_with_its_words(bench: ChatBench) -> None:
    (link,) = _row(bench, _start(bench, FACT_LINK)).links
    assert link == SentLink("fact", FACT_ID, "Tea is green. Milk is oat.", WORDS, False)


def test_a_linked_artifact_is_saved_with_its_version(bench: ChatBench) -> None:
    artifact = artifact_made(bench, "Boat trip")
    (link,) = _row(bench, _send(bench, f"lamplighter://artifact/{artifact}")).links
    assert link == SentLink("artifact", artifact, "Boat trip", "", False, at=1)


def test_a_private_artifact_is_not_linked_in_an_ordinary_chat(bench: ChatBench) -> None:
    link = f"lamplighter://artifact/{artifact_made(bench, 'Boat trip', private=True)}"
    _refused(bench, _send(bench, link), "private_thing", PRIVATE_THING)


@pytest.mark.parametrize("outside", [False, True])
def test_a_linked_job_is_saved_with_its_name(bench: ChatBench, outside: bool) -> None:
    prices = replace(job("prices"), name="Trip prices", outside=outside)
    set_up(bench, prices, "2026-11-26T07:00:00.000Z")
    (link,) = _row(bench, _start(bench, JOB_LINK)).links
    assert link == SentLink("job", "prices", "Trip prices", "Trip prices", outside)


def test_a_private_job_is_linked_only_in_private(bench: ChatBench) -> None:
    prices = replace(job("prices", channel="terminal"), private=True)
    set_up(bench, prices, "2026-11-26T07:00:00.000Z")
    _refused(bench, _send(bench, JOB_LINK), "private_thing", PRIVATE_THING)
    assert _row(bench, _start(bench, JOB_LINK)).private


def test_each_thing_is_linked_once_whichever_part_of_it_the_link_names(
    bench: ChatBench,
) -> None:
    links = (FACT_LINK, f"{LINK}/2", LINK, f"{LINK}?at=3", FACT_LINK)
    row = _row(bench, _send(bench, *links))
    assert [link.id for link in row.links] == [FACT_ID, TRIP]


def test_chats_linked_together_share_the_room_of_one_message(
    bench: ChatBench,
) -> None:
    for chat in ("sess-b", "sess-c"):
        for number in range(12):
            answered(bench, chat, f"Ask {number}", "y" * 2_000)
    links = (LINK, "lamplighter://chat/sess-b", "lamplighter://chat/sess-c")
    trip, *long = _row(bench, _send(bench, *links)).links
    assert trip.full_from is None
    assert all(link.full_from is not None and link.turns == 12 for link in long)
    assert sum(len(link.shown) for link in (trip, *long)) <= MOST_SHOWN_CHARS


def test_a_file_and_a_linked_chat_share_the_room_of_one_message(
    bench: ChatBench,
) -> None:
    for number in range(12):
        answered(bench, "sess-b", f"Ask {number}", "y" * 2_000)
    text = b"Tea. " * 8_000
    params = records.FileAddParams(
        upload="up-1",
        name="tea.txt",
        size=len(text),
        offset=0,
        base64=base64.b64encode(text).decode("ascii"),
    )
    added = run(file_add(bench.context, params))
    assert isinstance(added, records.FileAddReturns) and added.file, added
    sent = _send(bench, "lamplighter://chat/sess-b", files=(added.file.blob.id,))
    row = _row(bench, sent)
    half = MOST_SHOWN_CHARS // 2
    assert len(row.files[0].shown) == half
    assert half // 2 < len(row.links[0].shown) <= half


@pytest.mark.parametrize(
    "link",
    [
        "Porto",
        "https://example.com",
        "lamplighter://skill/notes",
        "lamplighter://chat/",
    ],
)
def test_a_text_that_links_nothing_a_message_can_is_refused(
    bench: ChatBench, link: str
) -> None:
    _refused(bench, _send(bench, link), "bad_request", NOT_A_LINK)


@pytest.mark.parametrize(
    "link", ["chat/sess-gone", "fact/m-00000000000a", "job/prices"]
)
def test_a_thing_that_is_gone_sends_nothing(bench: ChatBench, link: str) -> None:
    _refused(bench, _send(bench, f"lamplighter://{link}"), "no_such", GONE)


def test_a_chat_is_not_linked_in_itself(bench: ChatBench) -> None:
    link = f"lamplighter://chat/{HERE}"
    _refused(bench, _send(bench, link), "bad_request", ITSELF)


def test_a_private_chat_makes_a_new_chat_private_and_is_refused_in_an_ordinary_one(
    bench: ChatBench,
) -> None:
    answered(bench, "sess-p", "A secret.", "Kept.", private=True)
    # Private once is private for good, whatever its last run was.
    answered(bench, "sess-p", "Go on.", "Yes.")
    link = "lamplighter://chat/sess-p"
    _refused(bench, _send(bench, link), "private_thing", PRIVATE_THING)
    answer = _start(bench, LINK, link)
    row = _row(bench, answer)
    assert row.private and len(row.links) == 2
    session = cast(JsonObject, cast(JsonObject, answer)["session"])
    assert session["private"] is True


def test_a_private_fact_does_the_same(tmp_path: Path) -> None:
    private = by_command(FACT_ID, WORDS, private=True)
    bench = link_bench(chat_bench(tmp_path), private)
    answered(bench, HERE, "Hello.", "Hi.")
    _refused(bench, _send(bench, FACT_LINK), "private_thing", PRIVATE_THING)
    assert _row(bench, _start(bench, FACT_LINK)).private


def test_a_private_chat_links_another(bench: ChatBench) -> None:
    answered(bench, HERE, "Now in private.", "Yes.", private=True)
    answered(bench, TRIP, "In private too.", "Yes.", private=True)
    assert [link.id for link in _row(bench, _send(bench, LINK)).links] == [TRIP]


def _linked(bench: ChatBench, *links: SentLink) -> None:
    """Save a turn here whose message links these."""
    message = replace(inbound("m-linked", "Look."), links=links)
    go_on(bench, HERE, user_message_payload(message), "Seen.")


def _trip_at(bench: ChatBench, turn: int) -> SentLink:
    at = turns_of(bench.events(TRIP))[turn - 1].ends_at
    return SentLink("chat", TRIP, "Where to?", "Made up.", False, at, turn)


def test_a_later_message_says_what_a_linked_chat_gained(bench: ChatBench) -> None:
    _linked(bench, _trip_at(bench, 1))
    row = _row(bench, _send(bench))
    last = bench.events(TRIP)[-1].seq
    assert row.newer == (NewerTurns(TRIP, count=1, first=2, at=last),)


def test_what_was_told_once_is_not_told_again(bench: ChatBench) -> None:
    first = _trip_at(bench, 1)
    _linked(bench, first)
    newer = (NewerTurns(TRIP, 1, 2, at=turns_of(bench.events(TRIP))[1].ends_at),)
    told = user_message_payload(replace(inbound("m-told", "Hm."), newer=newer))
    go_on(bench, HERE, told, "Yes.")
    assert _row(bench, _send(bench)).newer == ()


def test_a_chat_linked_again_is_shown_anew_and_not_told_as_newer(
    bench: ChatBench,
) -> None:
    _linked(bench, _trip_at(bench, 1))
    row = _row(bench, _send(bench, LINK))
    assert row.newer == () and row.links[0].turns == 2


def test_nothing_is_told_of_a_linked_chat_that_turned_private(
    bench: ChatBench,
) -> None:
    _linked(bench, _trip_at(bench, 1))
    answered(bench, TRIP, "A secret.", "Kept.", private=True)
    assert _row(bench, _send(bench)).newer == ()


def test_a_changed_message_links_again_what_the_earlier_one_did(
    bench: ChatBench,
) -> None:
    linked = _trip_at(bench, 1)
    _linked(bench, linked)
    replaces = inbound_event_id("terminal", "m-linked")
    row = _row(bench, _send(bench, LINK, replaces=replaces))
    # Read anew while it is there.
    assert row.links[0].turns == 2 and row.newer == ()


def test_a_changed_message_keeps_a_link_to_a_chat_that_is_gone_since(
    bench: ChatBench,
) -> None:
    linked = _trip_at(bench, 1)
    _linked(bench, linked)
    bench.deleted(TRIP)
    replaces = inbound_event_id("terminal", "m-linked")
    row = _row(bench, _send(bench, LINK, FACT_LINK, replaces=replaces))
    assert row.links[0] == linked and row.links[1].id == FACT_ID


def test_a_changed_message_is_told_what_a_chat_linked_before_it_gained(
    bench: ChatBench,
) -> None:
    _linked(bench, _trip_at(bench, 1))
    answered(bench, HERE, "Tea?", "Green.", native_id="m-tea")
    replaces = inbound_event_id("terminal", "m-tea")
    row = _row(bench, _send(bench, replaces=replaces))
    assert [each.first for each in row.newer] == [2]


def test_a_changed_message_that_links_a_chat_no_more_is_told_nothing_of_it(
    bench: ChatBench,
) -> None:
    _linked(bench, _trip_at(bench, 1))
    replaces = inbound_event_id("terminal", "m-linked")
    assert _row(bench, _send(bench, replaces=replaces)).newer == ()


def test_a_changed_message_can_t_link_something_private_either(
    bench: ChatBench,
) -> None:
    answered(bench, "sess-p", "A secret.", "Kept.", private=True)
    answered(bench, HERE, "Tea?", "Green.", native_id="m-tea")
    replaces = inbound_event_id("terminal", "m-tea")
    found = _send(bench, "lamplighter://chat/sess-p", replaces=replaces)
    _refused(bench, found, "private_thing", PRIVATE_THING)


def test_a_run_done_again_links_the_same_as_before(bench: ChatBench) -> None:
    linked = _trip_at(bench, 1)
    _linked(bench, linked)
    last = bench.events(HERE)[-1].run_id
    assert last is not None
    params = records.RunAgainParams(run=last, request_id="req-1")
    answer = run(bench.runner(ACTS).run("run.again", params, CLIENT))
    assert _row(bench, answer).links == (linked,)
