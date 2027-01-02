"""What you can link as you type its name, and what a chat links and is linked in."""

from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from lamplighter.app.link.chat_links import READS, link_find, link_list
from lamplighter.core.chat_turns import turns_of
from lamplighter.core.user_message import user_message_payload
from lamplighter.ports import SentLink
from lamplighter.ports import owner_records as records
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
MINE = by_command("m-0000000000a3", "Tea is mine.", kept_here=True)


@pytest.fixture
def bench(tmp_path: Path) -> ChatBench:
    """Give a chat here, one on a trip, one that was kept here once, and facts."""
    made = link_bench(chat_bench(tmp_path), TEA, HELD, MINE)
    answered(made, TRIP, "Trip to Porto, with tea", "Good.")
    run(made.clock.sleep(60))
    answered(made, SECRET, "Secret trip", "Kept.", kept_here=True)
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


def _runs_here(bench: ChatBench, chat: str) -> None:
    answered(bench, chat, "On this Mac.", "Yes.", kept_here=True)


def _link(bench: ChatBench, chat: str, *links: SentLink) -> None:
    message = replace(inbound(f"m-{chat}", "Look."), links=links)
    go_on(bench, chat, user_message_payload(message), "Seen.", native_id=f"m-{chat}")


def _trip(at: int = 1) -> SentLink:
    return SentLink("chat", TRIP, "An old name", "Made up.", False, at, 1)


def test_a_choice_has_the_name_the_link_and_the_marks_of_its_thing(
    bench: ChatBench,
) -> None:
    (mine, chat, fact) = _find(bench, "tea", session=HERE)
    assert chat == records.LinkChoice(
        thing_kind="chat",
        id=TRIP,
        link=LINK,
        title="Trip to Porto, with tea",
        at=bench.events(TRIP)[-1].at,
        kept_here=False,
    )
    assert (fact.thing_kind, fact.link, fact.title, fact.kept_here) == (
        "fact",
        f"lamplighter://fact/{TEA.id}",
        "Tea is green.",
        False,
    )
    # What is kept on this Mac says so, for the line that asks before it goes.
    assert (mine.id, mine.kept_here) == (MINE.id, True)


def test_an_artifact_is_found_by_its_title(bench: ChatBench) -> None:
    artifact = artifact_made(bench, "Porto: what to see")
    kept = artifact_made(bench, "Porto, kept to me", kept_here=True)
    first, *_ = _find(bench, "porto see", session=HERE)
    assert (first.thing_kind, first.id, first.title, first.link) == (
        "artifact",
        artifact,
        "Porto: what to see",
        f"lamplighter://artifact/{artifact}",
    )
    # One kept on this Mac is listed too, and says so: Send asks before it goes.
    marks = {each.id: each.kept_here for each in _find(bench, "porto", session=HERE)}
    assert (marks[artifact], marks[kept]) == (False, True)


def test_every_word_typed_starts_a_word_of_the_name(bench: ChatBench) -> None:
    for words, found in (
        ("por TRI", [TRIP]),
        ("porto,", [TRIP]),
        ("orto", []),
        ("trip lisbon", []),
    ):
        assert [each.id for each in _find(bench, words, session=HERE)] == found


def test_every_chat_is_offered_all_you_have_but_itself(
    bench: ChatBench,
) -> None:
    offered = {each.id: each.kept_here for each in _find(bench, "")}
    assert offered == {HERE: False, SECRET: True, TRIP: False, TEA.id: False} | {
        MINE.id: True
    }
    # The chat itself is left out before they are counted.
    here = [each.id for each in _find(bench, "", session=HERE)]
    assert here == [MINE.id, SECRET, TRIP, TEA.id]
    assert [each.id for each in _find(bench, "", session=HERE, limit=1)] == [MINE.id]


def test_a_link_finds_the_one_thing_it_names(bench: ChatBench) -> None:
    assert [choice.id for choice in _find(bench, f" {LINK}/3?at=4\n")] == [TRIP]
    fact = f"lamplighter://fact/{TEA.id}"
    assert [choice.link for choice in _find(bench, fact)] == [fact]
    assert _find(bench, f"lamplighter://fact/{HELD.id}") == ()
    assert _find(bench, "lamplighter://chat/sess-nowhere") == ()
    secret = f"lamplighter://chat/{SECRET}"
    assert [choice.kept_here for choice in _find(bench, secret)] == [True]
    assert [choice.id for choice in _find(bench, secret, session=HERE)] == [SECRET]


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
            kept_here=False,
        ),
    )


def test_a_job_kept_here_is_offered_with_its_mark(bench: ChatBench) -> None:
    hidden = replace(job("trip-prices", channel="terminal"), kept_here=True)
    set_up(bench, hidden, "2026-11-26T07:00:00.000Z")
    (offered,) = _find(bench, "prices", session=HERE)
    assert offered.kept_here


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
        kept_here=False,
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


def test_a_chat_kept_here_since_is_still_named_to_you(bench: ChatBench) -> None:
    _link(bench, HERE, _trip())
    _runs_here(bench, TRIP)
    (used,) = _list(bench).uses
    assert (used.state, used.title) == ("there", "Trip to Porto, with tea")
    assert used.kept_here


def test_a_chat_lists_the_chats_it_is_used_in(bench: ChatBench) -> None:
    _link(bench, HERE, _trip())
    run(bench.clock.sleep(60))
    _link(bench, SECRET, _trip())
    users = _list(bench, TRIP).used_in
    assert [(user.id, user.title, user.state) for user in users] == [
        (SECRET, "Secret trip", "there"),
        (HERE, "Hello.", "there"),
    ]
    assert _list(bench).used_in == ()


def test_a_deleted_chat_is_not_offered_and_keeps_its_links_for_its_return(
    bench: ChatBench,
) -> None:
    _link(bench, HERE, _trip())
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
