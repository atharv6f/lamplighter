"""`question.history`: the questions that ended, newest first, with how each ended."""

from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.folding import session_events
from lamplighter.app.link.session_shelf import SessionShelf
from lamplighter.core.link import SessionFold, timeline_of
from lamplighter.ports import Failure
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import PAGE, Refusal, refusal

type _Place = tuple[str, str]

BAD_CURSOR = "cursor: not one this service gave."
BAD_LIMIT = "limit: must be 1 or more."


async def question_history(
    context: LinkContext, params: records.QuestionHistoryParams
) -> records.QuestionHistoryReturns | Refusal | Failure:
    """Give a page of the questions that ended, newest asked first, ties by id.

    No log index finds a question, so each session is read whole, the
    sessions with the newest activity first. A session is read only while
    it could still hold a question newer than the page's oldest: none is
    asked after a session's last activity. The cursor is the time and id of
    the last question on the page before, so a page never moves.
    """
    asked = _asked(params)
    if isinstance(asked, Refusal):
        return asked
    limit, after = asked
    # Taken first, so a question that ends after it comes on the stream.
    head = await context.log.head()
    if isinstance(head, Failure):
        return head
    folds = await _sessions(context, params.job)
    if isinstance(folds, Failure):
        return folds
    found: list[records.Question] = []
    for fold in folds:
        if _page_is_full(found, limit, fold):
            break
        questions = await _ended_questions(context, fold.session_id, head)
        if isinstance(questions, Failure):
            return questions
        found.extend(q for q in questions if after is None or _place(q) < after)
    shown = sorted(found, key=_place, reverse=True)
    page = shown[:limit]
    return records.QuestionHistoryReturns(
        questions=tuple(page),
        next="|".join(_place(page[-1])) if len(shown) > limit else None,
        at_pos=head,
    )


async def _sessions(
    context: LinkContext, job: str | None
) -> list[SessionFold] | Failure:
    # Every begun session, or only the job's, the newest activity first.
    parts = context.feed.parts
    infos = await context.log.sessions(None)
    if isinstance(infos, Failure):
        return infos
    folds = await context.own.get(SessionShelf).folds(parts.log, parts.outside, infos)
    if isinstance(folds, Failure):
        return folds
    begun = [
        fold
        for fold in folds
        if fold.session is not None and (job is None or _job_of(fold) == job)
    ]
    return sorted(begun, key=_last_at, reverse=True)


def _job_of(fold: SessionFold) -> str | None:
    # Its rehearsals are the job's too.
    assert fold.session is not None
    named = fold.session.job
    return None if named is None else named.job


def _page_is_full(found: list[records.Question], limit: int, fold: SessionFold) -> bool:
    # One past the page says whether there is more, so the page is full
    # once that many questions are newer than any this session can hold.
    if len(found) <= limit:
        return False
    oldest_needed = sorted(found, key=_place, reverse=True)[limit]
    return _last_at(fold) < oldest_needed.at


async def _ended_questions(
    context: LinkContext, session_id: str, head: int
) -> list[records.Question] | Failure:
    parts = context.feed.parts
    read = await session_events(parts.log, parts.outside, session_id, head + 1)
    if isinstance(read, Failure):
        return read
    return [
        item
        for item in timeline_of(*read).items
        if isinstance(item, records.Question) and item.ending is not None
    ]


def _asked(
    params: records.QuestionHistoryParams,
) -> tuple[int, _Place | None] | Refusal:
    limit = PAGE if params.limit is None else min(params.limit, PAGE)
    if limit < 1:
        return refusal("bad_request", BAD_LIMIT)
    if params.cursor is None:
        return limit, None
    at, mark, question_id = params.cursor.partition("|")
    if not at or not mark or not question_id:
        return refusal("bad_request", BAD_CURSOR)
    return limit, (at, question_id)


def _place(question: records.Question) -> _Place:
    # Saved times are all in one form, so they order as text.
    return question.at, question.id


def _last_at(fold: SessionFold) -> str:
    assert fold.session is not None
    return fold.session.last_at
