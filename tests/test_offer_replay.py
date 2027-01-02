"""What the saved chats say of the moment after each reply. The chats are made up."""

import asyncio
from datetime import UTC, date
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from lamplighter.adapters import ScriptedReply
from lamplighter.core import (
    Around,
    KnownJob,
    Moment,
    Replied,
    Replies,
    Typed,
    fold_reply,
    run_turn,
)
from lamplighter.core.offer_replay import facts_at, typed_part
from lamplighter.ports import (
    AboutThing,
    Failure,
    MemoryItem,
    RepairOf,
    ToolCallPart,
    to_plain,
    utc_text,
)
from tests.check_draft_kit import USAGE, played
from tests.loop_kit import in_memory, in_order, note_tools
from tests.memory_kit import item
from tests.model_by_request import ModelByRequest
from tests.offer_log import FRIDAY, OfferLog, before
from tests.run_history import SESSION, SPEC, inbound
from tests.test_run_rules import DONE, calls, note
from tests.waiting_clock import JumpingClock

NOTHING_AROUND = Around(jobs=(), facts=(), connected=())
PAGE = "https://tents.example/duo"


def replies(log: OfferLog, around: Around = NOTHING_AROUND) -> list[Replied]:
    found = Replies(utc_text(before(28)), UTC, around)
    for event in log.events:
        found.count(event)
    return found.found


def last(log: OfferLog, around: Around = NOTHING_AROUND) -> Moment:
    return replies(log, around)[-1].moment


def test_a_real_run_s_events_give_one_reply() -> None:
    async def scenario() -> list[Replied]:
        clock = JumpingClock()
        model = ModelByRequest(in_order(calls(note("c1")), DONE), clock, 0.0)
        loop = in_memory(model, clock, note_tools(clock))
        await loop.inbox.accept(inbound("n1", "Note the made-up numbers."))
        await run_turn(SESSION, SPEC, loop.deps)
        events = await loop.log.read(SESSION, 0)
        assert not isinstance(events, Failure)
        found = Replies(events[0].at, UTC, NOTHING_AROUND)
        for event in events:
            found.count(event)
        return found.found

    (replied,) = asyncio.run(scenario())
    assert replied.session_id == SESSION
    assert replied.moment.said == ("Note the made-up numbers.",)
    assert replied.moment.reply == "All done."


def test_a_moment_holds_that_day_of_the_chat_and_earlier_days_of_every_chat() -> None:
    log = OfferLog()
    log.chat("other", "Is the tent on sale?", before(7), [("web_fetch", PAGE)])
    log.chat("tent", "Yesterday's question", before(1))
    log.chat("other", "Said today, elsewhere")
    log.chat("tent", "Is it on sale?", calls=[("web_fetch", PAGE)])
    run = log.chat("tent", "And in blue?")
    replied = replies(log)[-1]
    assert (replied.session_id, replied.run_id) == ("tent", run)
    assert replied.moment == Moment(
        day=date(2026, 12, 18),
        said=("Is it on sale?", "And in blue?"),
        reply="Done.",
        past=(
            Typed(date(2026, 12, 11), "Is the tent on sale?", (PAGE,), "other"),
            Typed(date(2026, 12, 17), "Yesterday's question", (), "tent"),
        ),
        pages=(PAGE,),
    )


def test_a_day_is_the_one_where_they_are() -> None:
    log = OfferLog()
    log.chat("one", "Late", FRIDAY.replace(hour=23))
    found = Replies(utc_text(before(1)), ZoneInfo("Asia/Tokyo"), NOTHING_AROUND)
    for event in log.events:
        found.count(event)
    assert found.found[0].moment.day == date(2026, 12, 19)


def test_replies_before_the_time_asked_for_only_count_as_the_past() -> None:
    log = OfferLog()
    log.chat("one", "Long ago", before(40))
    log.chat("one", "Now")
    (replied,) = replies(log)
    assert [typed.text for typed in replied.moment.past] == ["Long ago"]


def test_what_nobody_typed_gives_no_moment() -> None:
    log = OfferLog()
    log.job("job-1", "stock-list")
    log.chat("one", "A forwarded text", outside=True)
    log.chat("one", "Sam Ortiz", answers="s/1/0/asked")
    assert not replies(log)
    log.chat("one", "Typed")
    assert last(log).said == ("Typed",)


@pytest.mark.parametrize("ready", [{"held": True}, {"run_reason": "stopped"}])
def test_a_reply_they_did_not_get_whole_gives_no_moment(ready: Any) -> None:
    log = OfferLog()
    log.chat("one", "Do it", ready=ready)
    assert not replies(log)


def test_a_job_s_reply_is_no_answer_to_what_was_typed_before() -> None:
    log = OfferLog()
    log.chat("job-1", "Shorter", ready={"run_reason": "stopped"})
    log.job("job-1", "stock-list")
    assert not replies(log)


def test_a_reply_is_taken_without_its_footer() -> None:
    log = OfferLog()
    ready = {
        "text": "Yes.\n\n[Nothing was changed.]",
        "footer": "[Nothing was changed.]",
    }
    log.chat("one", "Is it on sale?", ready=ready)
    assert last(log).reply == "Yes."


def test_only_a_page_with_an_address_on_the_web_counts() -> None:
    log = OfferLog()
    log.chat("one", "Look", calls=[("web_fetch", "about:blank"), ("shell", PAGE)])
    assert last(log).pages == ()


def test_a_held_reply_s_repair_answers_what_they_typed() -> None:
    log = OfferLog()
    log.chat("one", "Do it", ready={"held": True})
    log.chat("one", "Mend it.", channel="jobs", repair=RepairOf(1, 9))
    (replied,) = replies(log)
    assert replied.moment.said == ("Do it",)


def test_a_kept_chat_s_words_stay_in_kept_chats() -> None:
    log = OfferLog()
    log.chat("secret", "Private words", before(3), kept_here=True)
    log.chat("open", "Open words", before(2))
    log.chat("open", "Today")
    assert [typed.text for typed in last(log).past] == ["Open words"]
    log.chat("secret", "Today", kept_here=True)
    assert [t.text for t in last(log).past] == ["Private words", "Open words"]


def test_a_chat_is_about_its_job_or_the_one_that_was_open() -> None:
    log = OfferLog()
    log.job("job-1", "stock-list")
    log.chat("job-1", "Shorter")
    assert last(log).job == "stock-list"
    log.chat("one", "Every Friday", about=AboutThing("job", "sums"))
    assert last(log).job == "sums"
    log.chat("two", "Hello")
    assert last(log).job is None


def test_a_skill_counts_when_picked_or_loaded() -> None:
    log = OfferLog()
    log.chat("one", "Write it", skill="plain-words")
    assert last(log).skill == "plain-words"
    log.chat("two", "Write it")
    call = ToolCallPart("c1", "load_skill", {"name": "bug-report"})
    reply = fold_reply(played(ScriptedReply((call,), "tool_calls", USAGE)))
    log.insert_before_reply(
        ("model_response", to_plain(reply)),
        ("tool_result", {"call_id": "c1", "is_error": False}),
    )
    assert last(log).skill == "bug-report"
    # A call a stopped run left without its result is no load of the next run.
    log.chat("three", "Write it", ready={"run_reason": "stopped"})
    log.insert_before_reply(("model_response", to_plain(reply)))
    log.chat("three", "Go on")
    log.insert_before_reply(("tool_result", {"call_id": "c1", "is_error": False}))
    assert last(log).skill is None


@pytest.mark.parametrize(
    ("call", "done"),
    [
        (("remember", None), {"remember", "replace_fact"}),
        (("forget", None), {"replace_fact"}),
        (("change_job", "sums"), {"repeat", "watch", "change_job", "check"}),
        (("propose_skill", "skill:plain-words"), {"skill", "change_skill"}),
        (("change_skill", "skill:plain-words"), {"skill", "change_skill"}),
        (("write_file", "/made-up/plain-words/SKILL.md"), {"skill", "change_skill"}),
        (("write_file", "/made-up/notes.md"), set[str]()),
    ],
)
def test_what_a_chat_did_is_done(call: Any, done: set[str]) -> None:
    log = OfferLog()
    log.chat("one", "Do it", calls=[call])
    log.chat("one", "Thanks")
    assert last(log).done == done


def test_a_long_message_keeps_only_a_short_first_line() -> None:
    pasted = "word " * 300
    log = OfferLog()
    log.chat("one", f"Sum this up:\n{pasted}")
    assert (last(log).said, last(log).pasted) == (("Sum this up:",), True)
    assert typed_part(pasted) == ""
    assert typed_part("Two\nlines") == "Two\nlines"
    log.chat("two", pasted)
    assert len(replies(log)) == 1


def test_the_jobs_and_accounts_are_those_of_now() -> None:
    around = Around((KnownJob("sums", "Adds up."),), (item(),), ("gmail",))
    log = OfferLog()
    log.chat("one", "Hello")
    moment = last(log, around)
    assert (moment.jobs, moment.connected) == (around.jobs, ("gmail",))
    assert moment.facts == ("Sam is vegetarian and does not eat fish.",)


NOON = "2026-12-01T12:00:00.000Z"
SOONER, AFTER = "2026-11-30T12:00:00.000Z", "2026-12-02T12:00:00.000Z"


@pytest.mark.parametrize(
    ("fact", "used"),
    [
        (item(), True),
        (item(created_at=AFTER), False),
        (item(kept_here=True), False),
        (item(status="forgotten", changed_at=AFTER), True),
        (item(status="forgotten", changed_at=AFTER, kept_here=True), False),
        (item(status="forgotten", changed_at=SOONER), False),
        (item(status="rejected", changed_at=AFTER), False),
    ],
)
def test_the_facts_are_those_a_chat_used_then(fact: MemoryItem, used: bool) -> None:
    assert bool(facts_at([fact], NOON, kept_here=False)) is used
