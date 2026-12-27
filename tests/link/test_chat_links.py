"""What you can link as you type its name, and what a chat links and is linked in."""

from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from lamplighter.app.link.chat_links import READS, link_find, link_list
from lamplighter.core.chat_turns import turns_of
from lamplighter.core.event_types import PRIVACY_CHANGED
from lamplighter.core.user_message import user_message_payload
from lamplighter.ports import SentLink, side_log_id
from lamplighter.ports import owner_records as records
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_link import Refusal
from tests.link.chat_kit import ChatBench, chat_bench, run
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

HERE, SECRET = "sess-here", "sess-secret"
TEA = by_command("m-0000000000a1", "Tea is\ngreen.", changed_at="2026-11-26T01:00:00Z")
HELD = by_command("m-0000000000a2", "Tea is red.", status="quarantined")
MINE = by_command("m-0000000000a3", "Tea is mine.", private=True)


@pytest.fixture
def bench(tmp_path: Path) -> ChatBench:
    """Give a chat here, one on a trip, one that was private once, and facts."""
    made = link_bench(chat_bench(tmp_path), TEA, HELD, MINE)
    answered(made, TRIP, "Trip to Porto, with tea", "Good.")
    run(made.clock.sleep(60))
    answered(made, SECRET, "Secret trip", "Kept.", private=True)
    run(made.clock.sleep(60))
    answered(made, SECRET, "Go on.", "Yes.")
    run(made.clock.sleep(60))
    answered(made, HERE, "Hello.", "Hi.")
    return made


def _find(bench: ChatBench, words: str, **more: Any) -> tuple[records.LinkChoice, ...]:
    found = run(link_find(bench.context, records.LinkFindParams(words=words, **more)))
    assert isinstance(found, records.LinkFindReturns), found
    return found.choices


def _list(bench: ChatBench, session: str = HERE) -> records.LinkListReturns:
    found = run(link_list(bench.context, records.LinkListParams(session=session)))
    assert isinstance(found, records.LinkListReturns), found
    return found


def _go_private(bench: ChatBench, chat: str) -> None:
    answered(bench, chat, "In private.", "Yes.", private=True)


def _link(bench: ChatBench, chat: str, *links: SentLink) -> None:
    message = replace(inbound(f"m-{chat}", "Look."), links=links)
    go_on(bench, chat, user_message_payload(message), "Seen.", native_id=f"m-{chat}")


def _trip(at: int = 1) -> SentLink:
    return SentLink("chat", TRIP, "An old name", "Made up.", False, at, 1)


def test_a_choice_has_the_name_the_link_and_the_marks_of_its_thing(
    bench: ChatBench,
) -> None:
    (chat, fact) = _find(bench, "tea", session=HERE)
    assert chat == records.LinkChoice(
        thing_kind="chat",
        id=TRIP,
        link=LINK,
        title="Trip to Porto, with tea",
        at=bench.events(TRIP)[-1].at,
        private=False,
    )
    assert (fact.thing_kind, fact.link, fact.title, fact.private) == (
        "fact",
        f"lamplighter://fact/{TEA.id}",
        "Tea is green.",
        False,
    )


def test_an_artifact_is_found_by_its_title(bench: ChatBench) -> None:
    artifact = artifact_made(bench, "Porto: what to see")
    hidden = artifact_made(bench, "Porto, kept to me", private=True)
    first, *_ = _find(bench, "porto see", session=HERE)
    assert (first.thing_kind, first.id, first.title, first.link) == (
        "artifact",
        artifact,
        "Porto: what to see",
        f"lamplighter://artifact/{artifact}",
    )
    assert hidden not in {each.id for each in _find(bench, "porto", session=HERE)}
    assert hidden in {each.id for each in _find(bench, "porto")}


def test_every_word_typed_starts_a_word_of_the_name(bench: ChatBench) -> None:
    for words, found in (
        ("por TRI", [TRIP]),
        ("porto,", [TRIP]),
        ("orto", []),
        ("trip lisbon", []),
    ):
        assert [each.id for each in _find(bench, words, session=HERE)] == found


def test_a_new_chat_is_offered_private_things_and_an_ordinary_one_is_not(
    bench: ChatBench,
) -> None:
    offered = {each.id: each.private for each in _find(bench, "")}
    assert offered == {HERE: False, SECRET: True, TRIP: False, TEA.id: False} | {
        MINE.id: True
    }
    # They are left out before they are counted, and so is the chat itself.
    here = _find(bench, "", session=HERE)
    assert [each.id for each in here] == [TRIP, TEA.id]
    assert [each.id for each in _find(bench, "", session=HERE, limit=1)] == [TRIP]
    _go_private(bench, HERE)
    here = _find(bench, "", session=HERE)
    assert {each.id for each in here} == {SECRET, TRIP, TEA.id, MINE.id}


def test_a_link_finds_the_one_thing_it_names(bench: ChatBench) -> None:
    assert [choice.id for choice in _find(bench, f" {LINK}/3?at=4\n")] == [TRIP]
    fact = f"lamplighter://fact/{TEA.id}"
    assert [choice.link for choice in _find(bench, fact)] == [fact]
    assert _find(bench, f"lamplighter://fact/{HELD.id}") == ()
    assert _find(bench, "lamplighter://chat/sess-nowhere") == ()
    secret = f"lamplighter://chat/{SECRET}"
    assert [choice.private for choice in _find(bench, secret)] == [True]
    assert _find(bench, secret, session=HERE) == ()


def test_a_chat_that_was_private_once_is_offered_as_private(bench: ChatBench) -> None:
    off: JsonObject = {"session": SECRET, "to": False, "client": "made-up client"}
    bench.save(side_log_id(SECRET), PRIVACY_CHANGED, off)
    assert SECRET not in {each.id for each in _find(bench, "", session=HERE)}
    assert [each.private for each in _find(bench, "secret")] == [True]


def test_a_job_is_offered_by_its_name(bench: ChatBench) -> None:
    set_up(bench, job("trip-prices"), "2026-11-26T07:00:00.000Z")
    offer = _find(bench, "trip pri")
    assert offer == (
        records.LinkChoice(
            thing_kind="job",
            id="trip-prices",
            link="lamplighter://job/trip-prices",
            title=job("trip-prices").name,
            at="2026-11-26T07:00:00.000Z",
            private=False,
        ),
    )


def test_a_private_job_is_not_offered_in_an_ordinary_chat(bench: ChatBench) -> None:
    hidden = replace(job("trip-prices", channel="terminal"), private=True)
    set_up(bench, hidden, "2026-11-26T07:00:00.000Z")
    assert _find(bench, "prices", session=HERE) == ()
    (offered,) = _find(bench, "prices")
    assert offered.private


def test_a_chat_names_a_job_it_uses_as_it_is_called_now(bench: ChatBench) -> None:
    linked = SentLink("job", "trip-prices", "Old", "Old", False)
    _link(bench, HERE, linked)
    assert [use.state for use in _list(bench).uses] == ["deleted"]
    set_up(bench, job("trip-prices"), "2026-11-26T07:00:00.000Z")
    (use,) = _list(bench).uses
    assert (use.thing_kind, use.id, use.state) == ("job", "trip-prices", "there")
    assert use.title == job("trip-prices").name and use.newer_turns == 0


def test_a_job_s_run_is_not_offered_as_a_chat(bench: ChatBench) -> None:
    bench.started("sess-job", channel="jobs")
    answered(bench, "sess-job", "Porto notes", "Done.")
    assert [each.id for each in _find(bench, "porto")] == [TRIP]


@pytest.mark.parametrize("limit", [0, 1_000_000])
def test_a_limit_out_of_bounds_is_refused(bench: ChatBench, limit: int) -> None:
    params = records.LinkFindParams(words="", limit=limit)
    found = run(link_find(bench.context, params))
    assert isinstance(found, Refusal) and found.reason == "bad_request"


def test_a_session_that_is_not_there_is_refused(bench: ChatBench) -> None:
    asked = records.LinkFindParams(words="", session="sess-gone")
    listed = records.LinkListParams(session="sess-gone")
    for found in (
        run(link_find(bench.context, asked)),
        run(link_list(bench.context, listed)),
    ):
        assert isinstance(found, Refusal) and found.reason == "no_such"


def test_a_chat_lists_what_it_uses_as_it_is_now(bench: ChatBench) -> None:
    fact = SentLink("fact", TEA.id, "Tea", "Tea is green.", False)
    gone = SentLink("fact", "m-0000000000ff", "Gone", "Made up.", False)
    _link(bench, HERE, _trip(at=turns_of(bench.events(TRIP))[0].ends_at), fact, gone)
    answered(bench, TRIP, "When?", "In May.")
    uses = {each.id: each for each in _list(bench).uses}
    assert uses[TRIP] == records.LinkInUse(
        thing_kind="chat",
        id=TRIP,
        state="there",
        title="Trip to Porto, with tea",
        at=bench.events(HERE)[-3].at,
        newer_turns=1,
    )
    assert (uses[TEA.id].title, uses[TEA.id].newer_turns) == ("Tea is green.", 0)
    assert (uses[gone.id].state, uses[gone.id].title) == ("deleted", None)


def test_a_chat_lists_the_artifacts_it_uses(bench: ChatBench) -> None:
    artifact = artifact_made(bench, "Boat trip")
    _link(bench, HERE, SentLink("artifact", artifact, "An old name", "", False, 1))
    (used,) = _list(bench).uses
    assert (used.thing_kind, used.title, used.state) == (
        "artifact",
        "Boat trip",
        "there",
    )


def test_a_chat_that_turned_private_is_not_named_in_an_ordinary_one(
    bench: ChatBench,
) -> None:
    _link(bench, HERE, _trip())
    _go_private(bench, TRIP)
    (used,) = _list(bench).uses
    assert (used.state, used.title, used.newer_turns) == ("hidden", None, 0)
    _go_private(bench, HERE)
    (used,) = _list(bench).uses
    assert used.state == "there"


def test_a_chat_lists_the_chats_it_is_used_in(bench: ChatBench) -> None:
    _link(bench, HERE, _trip())
    run(bench.clock.sleep(60))
    _link(bench, SECRET, _trip())
    (user,) = _list(bench, TRIP).used_in
    assert (user.id, user.title, user.state) == (HERE, "Hello.", "there")
    # Only a private chat is told of the one that was private once.
    _go_private(bench, TRIP)
    assert [user.id for user in _list(bench, TRIP).used_in] == [SECRET, HERE]
    assert _list(bench).used_in == ()


def test_a_deleted_chat_is_not_offered_and_keeps_its_links_for_its_return(
    bench: ChatBench,
) -> None:
    _link(bench, HERE, _trip())
    _link(bench, SECRET, _trip())
    bench.deleted(TRIP)
    assert _find(bench, "porto") == () == _find(bench, LINK)
    assert [(use.id, use.state) for use in _list(bench).uses] == [(TRIP, "deleted")]
    bench.brought_back(TRIP)
    assert [use.state for use in _list(bench).uses] == ["there"]
    assert [user.id for user in _list(bench, TRIP).used_in] == [HERE]
    bench.deleted(HERE)
    assert _list(bench, TRIP).used_in == ()
    bench.brought_back(HERE)
    assert [user.id for user in _list(bench, TRIP).used_in] == [HERE]


def test_a_message_you_changed_uses_nothing_any_more(bench: ChatBench) -> None:
    _link(bench, HERE, _trip())
    (message,) = [e.event_id for e in bench.events(HERE) if "links" in e.payload]
    changed = {**user_message_payload(inbound("m-2", "Hm.")), "replaces": message}
    go_on(bench, HERE, changed, "Yes.")
    assert _list(bench).uses == ()
    assert _list(bench, TRIP).used_in == ()


def test_the_link_offers_both_reads() -> None:
    assert {"link.find": link_find, "link.list": link_list} == READS
