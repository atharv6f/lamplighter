"""`question.history`: the questions that ended, newest first, a page at a time."""

import dataclasses
from collections.abc import Sequence

from lamplighter.adapters.in_memory import InMemoryEventLog
from lamplighter.app.link import LinkContext, OwnParts
from lamplighter.app.link.feed import Feed
from lamplighter.app.link.question_history import (
    BAD_CURSOR,
    BAD_LIMIT,
    question_history,
)
from lamplighter.app.link.session_shelf import SessionShelf
from lamplighter.core.link import Outside
from lamplighter.ports import RUN_END, Event, Failure, ToolCallPart
from lamplighter.ports import owner_records as records
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_link import Refusal
from tests.link.feeds import save_made
from tests.link.made_events import Log
from tests.link.test_notices import context_of
from tests.link.test_session_reads import run

CALL = ToolCallPart(id="call-1", name="put", arguments={"name": "notes"})
DONE: JsonObject = {"reason": "done", "detail": "", "second_look": []}


def _asked(
    log: Log, question: str, ended: bool = True, ends_at: int | None = None
) -> list[Event]:
    # A session whose one run asked one question, which the run's end
    # ended, `ends_at` seconds in when given, or which is still open.
    events = [log.started(), log.run(), log.asked_model()]
    reply = log.replied(CALL)
    asked = log.question(reply.seq, approval_id=question)
    if ends_at is not None:
        log.pos = ends_at - 1
    ending = [log.in_run(RUN_END, DONE)] if ended else []
    return [*events, reply, asked, *ending]


def _session(name: str, begins: int) -> Log:
    # Each session's own log, its times starting `begins` seconds in.
    return Log(pos=begins, session=name * 64)


def _context(*events: Event) -> LinkContext:
    log = InMemoryEventLog({}, 200_000)
    run(save_made(log, *events))
    return dataclasses.replace(context_of(log), own=OwnParts([SessionShelf()]))


def _history(
    context: LinkContext, **asked: object
) -> records.QuestionHistoryReturns | Refusal | Failure:
    params = records.QuestionHistoryParams(**asked)  # type: ignore[arg-type]
    return run(question_history(context, params))


def _page(context: LinkContext, **asked: object) -> records.QuestionHistoryReturns:
    found = _history(context, **asked)
    assert isinstance(found, records.QuestionHistoryReturns), found
    return found


def test_the_questions_that_ended_come_newest_first() -> None:
    early, late, open_one = _session("e", 0), _session("l", 20), _session("o", 40)
    context = _context(
        *_asked(early, "q-early"),
        *_asked(late, "q-late"),
        *_asked(open_one, "q-open", ended=False),
    )

    page = _page(context)

    assert [q.id for q in page.questions] == ["q-late", "q-early"]
    assert [q.ending for q in page.questions] == ["run_ended", "run_ended"]
    assert page.next is None
    assert page.at_pos == run(context.log.head())


def test_a_page_ends_where_the_next_begins() -> None:
    logs = [_session(name, 10 * place) for place, name in enumerate("abcd")]
    context = _context(*(e for n, log in enumerate(logs) for e in _asked(log, f"q{n}")))

    first = _page(context, limit=3)
    assert [q.id for q in first.questions] == ["q3", "q2", "q1"]
    assert first.next is not None
    second = _page(context, limit=3, cursor=first.next)
    assert [q.id for q in second.questions] == ["q0"]
    assert second.next is None


def test_only_the_jobs_questions_when_asked() -> None:
    chat, job = _session("c", 0), _session("j", 20)
    context = _context(*_asked(chat, "q-chat"), *_asked(job, "q-job"))
    digest = records.JobName(job="made-up-job", kept_here=False, rehearsal=False)

    async def outside(session_id: str, own: Sequence[Event]) -> Outside:
        del own
        return Outside(job=digest if session_id == job.session else None)

    parts = dataclasses.replace(context.feed.parts, outside=outside)
    context = dataclasses.replace(context, feed=Feed(parts, 0))

    assert [q.id for q in _page(context, job="made-up-job").questions] == ["q-job"]
    assert _page(context, job="other-job").questions == ()


def test_a_cursor_or_limit_the_service_did_not_give_is_refused() -> None:
    context = _context(*_asked(_session("a", 0), "q"))
    for asked, text in (
        ({"cursor": "nonsense"}, BAD_CURSOR),
        ({"limit": 0}, BAD_LIMIT),
    ):
        found = _history(context, **asked)
        assert isinstance(found, Refusal), found
        assert (found.reason, found.message.text) == ("bad_request", text)


def test_a_session_active_after_the_page_is_read_for_newer_questions() -> None:
    # Busy but old questions, then one newer question in a session whose
    # last activity is older than theirs: it still heads the page.
    first, second = _session("a", 0), _session("b", 10)
    newest = _session("c", 60)
    context = _context(
        *_asked(first, "q-first", ends_at=100),
        *_asked(second, "q-second", ends_at=90),
        *_asked(newest, "q-newest", ends_at=85),
    )

    page = _page(context, limit=1)

    assert [q.id for q in page.questions] == ["q-newest"]
    assert page.next is not None


def test_sessions_are_read_newest_activity_first_whatever_their_ids() -> None:
    # By id, a quiet session comes before the one with the newest question;
    # read in that order, the quiet one would end the page too soon.
    first, second = _session("a", 20), _session("b", 30)
    quiet, newest = _session("c", 0), _session("d", 40)
    context = _context(
        *_asked(first, "q-first", ends_at=100),
        *_asked(second, "q-second", ends_at=90),
        *_asked(quiet, "q-quiet"),
        *_asked(newest, "q-newest", ends_at=85),
    )

    assert [q.id for q in _page(context, limit=1).questions] == ["q-newest"]
