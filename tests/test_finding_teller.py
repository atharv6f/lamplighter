"""What a check found, on its way into the check's chat."""

from dataclasses import replace
from pathlib import Path

import pytest

from lamplighter.core.event_types import RUN_SEEN
from lamplighter.core.link import run_entries
from lamplighter.core.link.project_run import run_seen
from lamplighter.core.run_view import view_of
from lamplighter.ports import Failure, FindingQuestion, NewEvent, Outbound
from tests.check_chat_kit import CheckChat, run, says
from tests.span_checks import spans_wrong
from tests.watch_kit import ANYONE, CHAT, PARKING, finding

DUE = "Sign the lease by Friday"
MUST = {"user_must": DUE, "otherwise": "Rosa offers it to someone else"}
WHAT_TO_SAY = FindingQuestion(
    "What should I tell Rosa?", ("I'll sign it by Friday", "I need more time")
)
SAID = (
    "**Rosa sent the lease.** It is attached, and she wrote that nothing else changed."
)


class _Killed(Exception):
    """The service died here."""


@pytest.fixture
def chat(tmp_path: Path) -> CheckChat:
    return CheckChat(tmp_path)


def test_a_finding_stands_in_its_chat_once_and_is_sent_once(chat: CheckChat) -> None:
    chat.found(finding())
    chat.tick()
    chat.tick()

    assert chat.replies == ["I will.", SAID]
    assert chat.sent == ["I will.", SAID]
    assert chat.waiting == ()
    assert len(chat.asked) == 1, "no model is asked to tell a finding"


def test_the_chat_goes_on_from_a_finding(chat: CheckChat) -> None:
    chat.found(finding())
    chat.tick()
    chat.write("Thanks.", says("Good."))

    texts = [
        part.text
        for message in chat.asked[-1].messages
        for part in message.parts
        if part.kind == "text"
    ]
    (note,) = [text for text in texts if text.startswith("[Nobody typed this.")]
    assert '"The lease"' in note
    assert texts[texts.index(note) + 1] == SAID
    view = view_of(chat.events)
    assert not isinstance(view, Failure)
    assert view.tainted
    assert [words for _, words in view.your_words] == [
        "Tell me about the lease.",
        "Thanks.",
    ]


def test_the_note_is_shown_to_nobody(chat: CheckChat) -> None:
    before = chat.folded
    chat.found(finding())
    chat.tick()

    after = chat.folded
    assert after.run is not None and after.run.trigger == "found"
    assert after.run.state == "ended"
    assert after.own_run == before.run
    assert spans_wrong(chat.events) == []


def test_what_you_must_do_needs_you_until_you_write(chat: CheckChat) -> None:
    now = chat.clock.now()
    chat.found(finding(**MUST))
    chat.tick()
    chat.found(finding("two", headline="Parking is free"))
    chat.tick()

    (entry,) = run_entries((chat.folded,), now)
    assert (entry.kind, entry.session) == ("yours_to_do", CHAT)
    assert entry.said is not None and entry.said.text == DUE
    assert f"Yours to do: {DUE}." in chat.replies[1]

    chat.write("I signed it.", says("Good."))
    assert run_entries((chat.folded,), now) == ()


def test_what_you_must_do_is_done_once_you_mark_it(chat: CheckChat) -> None:
    now = chat.clock.now()
    chat.found(finding(**MUST))
    chat.tick()
    # News after it, so that it is no longer the chat's newest run.
    chat.found(finding("two", headline="Parking is free"))
    chat.tick()
    before = chat.folded
    (left,) = before.found_runs

    marked = replace(chat.events[-1], type=RUN_SEEN, payload={"runs": [left.id]})
    after = run_seen(before, marked)
    assert after is not None
    assert run_entries((after.fold,), now) == ()


def test_a_question_has_ready_answers_and_your_answer_closes_it(
    chat: CheckChat,
) -> None:
    chat.found(finding(question=WHAT_TO_SAY, **MUST))
    chat.tick()

    choice = chat.folded.choice
    assert choice is not None
    assert choice.question.text == WHAT_TO_SAY.text
    assert tuple(answer.text for answer in choice.answers) == WHAT_TO_SAY.answers
    now = chat.clock.now()
    assert [one.kind for one in run_entries((chat.folded,), now)] == ["choice"]

    chat.write("I need more time", says("I'll write that."), answers=choice.id)
    assert chat.folded.choice is None


def test_news_is_one_message_and_a_question_has_its_own(chat: CheckChat) -> None:
    chat.found(
        finding("asks", question=WHAT_TO_SAY, **MUST),
        finding("news", headline="The heating is fixed"),
        finding("due", headline="A form is missing", by="2026-12-27T17:00:00.000Z"),
    )
    chat.tick()

    _, news, question = chat.replies
    assert news.index("A form is missing") < news.index("The heating is fixed")
    assert question.startswith("**Rosa sent the lease.**")
    assert question.endswith("1. I'll sign it by Friday\n2. I need more time")


def test_a_finding_waits_while_a_chat_is_carried_on(chat: CheckChat) -> None:
    chat.found(finding())
    chat.busy = True
    chat.tick()
    assert chat.replies == ["I will."]
    (waits,) = chat.waiting
    assert waits.due_at is not None, "the app may show it all the same"

    chat.busy = False
    chat.tick()
    assert chat.replies == ["I will.", SAID]


def test_a_finding_waits_while_its_chat_has_a_run_open(chat: CheckChat) -> None:
    opened_run = [
        replace(event, run_id="open")
        for event in _as_new(chat)
        if event.type == "run_started"
    ]
    assert not isinstance(
        run(chat.log.append(CHAT, opened_run, chat.events[-1].seq)), Failure
    )
    chat.found(finding())
    chat.tick()
    assert chat.replies == ["I will."]
    assert len(chat.waiting) == 1


def _as_new(chat: CheckChat) -> list[NewEvent]:
    return [
        NewEvent(type=e.type, v=e.v, payload=e.payload, at=e.at, run_id=e.run_id)
        for e in chat.events
    ]


def test_a_kill_after_the_message_is_saved_sends_it_once(chat: CheckChat) -> None:
    chat.found(finding())

    async def dies(out: Outbound) -> Failure:
        del out
        raise _Killed

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(chat.outbox, "enqueue", dies)
        with pytest.raises(_Killed):
            run(chat.teller.tick())
    assert chat.replies == ["I will.", SAID]
    assert len(chat.waiting) == 1

    chat.tick()
    assert chat.replies == ["I will.", SAID]
    assert chat.sent == ["I will.", SAID]
    assert chat.waiting == ()


def test_a_deleted_chat_is_left_alone(chat: CheckChat) -> None:
    chat.found(finding())
    chat.connection.execute("DELETE FROM events")
    chat.connection.commit()
    chat.tick()
    assert chat.events == ()
    assert [saved.due_at for saved in chat.waiting] == [None]


def test_a_topic_taken_out_is_not_told(chat: CheckChat) -> None:
    assert chat.check.watch is not None
    chat.found(finding(), finding("two", topic=PARKING.about))
    chat.tick()
    assert chat.replies == ["I will.", SAID]
    assert chat.waiting == ()


def test_a_check_that_looks_widely_tells_two_a_day_as_they_come(tmp_path: Path) -> None:
    chat = CheckChat(tmp_path, ANYONE)
    for n in range(3):
        chat.found(finding(f"f{n}", topic=None, headline=f"Thing {n}"))
        chat.tick()
    assert [reply[:11] for reply in chat.replies[1:]] == ["**Thing 0.*", "**Thing 1.*"]
    assert [saved.finding.id for saved in chat.waiting] == ["f2"]


def test_a_finding_kept_on_this_mac_makes_its_run_so(chat: CheckChat) -> None:
    chat.found(finding(kept_here=True))
    chat.tick()
    folded = chat.folded.run
    assert folded is not None and folded.kept_here
