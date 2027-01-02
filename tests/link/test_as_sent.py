"""The fields about now are filled as a record leaves the service, and only those."""

from dataclasses import replace

import pytest

from lamplighter.core.link import (
    Now,
    Outside,
    ServiceNow,
    SessionFold,
    as_sent,
    fold,
    new_fold,
    now_of,
    question_as_sent,
    session_as_sent,
    waiting_as_sent,
    waiting_message,
)
from lamplighter.ports import Event, Inbound, Sender, ToolCallPart, approval_code
from lamplighter.ports.json_value import JsonValue
from lamplighter.ports.owner_records import (
    AUTHENTICATION_VALUES,
    ItemChange,
    Question,
    SessionChange,
    SessionState,
)
from tests.link.made_events import SESSION, Log


def _session_change() -> SessionChange:
    [change] = fold(new_fold(SESSION, Outside()), Log().started()).changes
    assert isinstance(change, SessionChange)
    return change


@pytest.mark.parametrize("state", ["idle", "waiting", "working", "asking", "kept"])
def test_a_session_is_sent_with_its_state_now(state: SessionState) -> None:
    change = _session_change()
    sent = as_sent(change, Now(states={SESSION: state}))
    assert isinstance(sent, SessionChange)
    assert sent.session.state == state
    assert sent.session == session_as_sent(change.session, Now(states={SESSION: state}))


def test_nothing_but_the_state_changes() -> None:
    change = _session_change()
    sent = as_sent(change, Now(states={SESSION: "kept"}))
    assert isinstance(sent, SessionChange)
    assert replace(sent.session, state=change.session.state) == change.session


def test_a_session_whose_state_was_not_given_is_the_callers_mistake() -> None:
    with pytest.raises(KeyError):
        as_sent(_session_change(), Now(states={}))


def test_a_change_with_no_field_about_now_is_sent_as_it_is() -> None:
    log = Log()
    started = fold(new_fold(SESSION, Outside()), log.started()).fold
    [_, mark] = fold(started, log.mode("ask", "auto")).changes
    assert isinstance(mark, ItemChange)
    assert as_sent(mark, Now(states={})) is mark


def _question_change(**more: JsonValue) -> ItemChange:
    log = Log()
    state = new_fold(SESSION, Outside())
    for event in (log.started(), log.run(), log.asked_model()):
        state = fold(state, event).fold
    call = ToolCallPart(id="call-1", name="put", arguments={"name": "notes"})
    reply = log.replied(call)
    state = fold(state, reply).fold
    asked = log.question(reply.seq)
    asked = replace(asked, payload={**asked.payload, **more})
    [question, *_] = fold(state, asked).changes
    assert isinstance(question, ItemChange)
    return question


def _sent_question(change: ItemChange, now: Now) -> Question:
    sent = as_sent(change, now)
    assert isinstance(sent, ItemChange) and isinstance(sent.item, Question)
    return sent.item


def test_a_strong_question_takes_the_proofs_taken_now() -> None:
    change = _question_change(code_reason="cannot_undo", action_class="irreversible")
    now = Now(states={}, proofs=("presence", "signature", "code"))
    question = _sent_question(change, now)
    assert question.accepts == ("presence", "signature", "code")
    assert question.sign == (
        f"Lamplighter confirmation\nq1\nyes\n{'a' * 64}\n{question.expires_at}"
    )
    assert question.code == approval_code("q1")
    assert isinstance(change.item, Question)
    assert question == question_as_sent(change.item, now)


def test_always_has_a_sign_text_of_its_own_only_where_it_is_offered() -> None:
    strong: dict[str, JsonValue] = {
        "code_reason": "cannot_undo",
        "action_class": "irreversible",
    }
    now = Now(states={}, proofs=("signature",))
    offered = _question_change(**strong, always=["sips", "*"])
    question = _sent_question(offered, now)
    assert question.always == ("sips", "*")
    assert question.sign_always is not None and question.sign_always != question.sign
    assert _sent_question(_question_change(**strong), now).sign_always is None
    unsigned = _sent_question(offered, Now(states={}, proofs=("presence",)))
    assert (unsigned.always, unsigned.sign_always) == (("sips", "*"), None)


def test_the_level_sent_is_the_one_your_setting_gives() -> None:
    strong = _question_change(sensitive=True, deletes=True)
    press = _question_change(code_reason="others_see", sensitive=False)
    proofs = ("presence", "code")
    found = {
        asked_at: tuple(
            (sent.level, sent.accepts)
            for sent in (
                _sent_question(change, Now({}, proofs, asked_at))
                for change in (strong, press)
            )
        )
        for asked_at in AUTHENTICATION_VALUES
    }
    assert found == {
        "sensitive": (("strong", proofs), ("press", ())),
        "all": (("strong", proofs), ("strong", proofs)),
        "never": (("press", ()), ("press", ())),
    }
    assert isinstance(strong.item, Question) and strong.item.deletes is True


def test_always_takes_a_proof_though_the_call_itself_takes_a_press() -> None:
    offered = _question_change(sensitive=False, always=["sips", "*"])
    sent = _sent_question(offered, Now({}, ("presence", "code")))
    assert (sent.level, sent.accepts, sent.accepts_always) == (
        "press",
        (),
        ("presence",),
    )
    signed = _sent_question(offered, Now({}, ("signature",)))
    assert signed.sign is None and signed.sign_always is not None
    never = _sent_question(offered, Now({}, ("signature",), "never"))
    assert (never.accepts_always, never.sign_always) == ((), None)
    plain = _question_change(sensitive=False)
    assert _sent_question(plain, Now({}, ("presence",))).accepts_always is None


def test_a_strong_question_names_a_sign_text_or_code_only_when_taken() -> None:
    change = _question_change(code_reason="cannot_undo", action_class="irreversible")
    question = _sent_question(change, Now(states={}, proofs=("presence",)))
    assert (question.accepts, question.sign, question.code) == (
        ("presence",),
        None,
        None,
    )


def test_a_press_or_an_ended_question_takes_no_proof() -> None:
    proofs = Now(states={}, proofs=("presence", "code"))
    press = _sent_question(_question_change(), proofs)
    assert (press.accepts, press.sign, press.code) == ((), None, None)
    strong = _question_change(code_reason="cannot_undo", action_class="irreversible")
    assert isinstance(strong.item, Question)
    ended = replace(strong, item=replace(strong.item, ending="expired"))
    assert _sent_question(ended, proofs).accepts == ()


@pytest.mark.parametrize(("state", "kept"), [("kept", True), ("waiting", False)])
def test_a_waiting_message_is_kept_exactly_when_its_session_is(
    state: SessionState, kept: bool
) -> None:
    row = Inbound(
        channel="telegram",
        native_id="n1",
        conversation=SESSION,
        sender=Sender(id="owner", verified=True),
        kind="message",
        text="Made up.",
        sent_at="2026-12-01T09:00:00.000Z",
        received_at="2026-12-01T09:00:00.000Z",
    )
    waiting = waiting_message(row, new_fold(SESSION, Outside()), "auto")
    sent = waiting_as_sent(waiting, Now(states={SESSION: state}))
    assert (sent.session.state, sent.message.kept) == (state, kept)
    assert replace(sent.message, kept=False) == waiting.message


def _folded(*events: Event) -> SessionFold:
    state = new_fold(events[0].session_id if events else SESSION, Outside())
    for event in events:
        state = fold(state, event).fold
    return state


def _service(
    safe: bool = False, waiting: bool = False, carried: bool = False
) -> ServiceNow:
    return ServiceNow(
        safe=safe,
        waiting=frozenset({SESSION}) if waiting else frozenset(),
        carried=frozenset({SESSION}) if carried else frozenset(),
        proofs=("presence",),
    )


def test_the_state_now_is_worked_out_from_the_service_and_the_fold() -> None:
    log = Log()
    started = _folded(log.started())
    running = _folded(log.started(), log.run())
    assert now_of(_service(), [started]).states == {SESSION: "idle"}
    assert now_of(_service(waiting=True), [started]).states == {SESSION: "waiting"}
    assert now_of(_service(waiting=True, carried=True), [running]).states == {
        SESSION: "working"
    }
    assert now_of(_service(safe=True, waiting=True), [running]).states == {
        SESSION: "kept"
    }
    assert now_of(_service(), [started]).proofs == ("presence",)


def test_an_ended_run_is_not_working_and_an_open_question_is_asking() -> None:
    log = Log()
    ended = _folded(
        log.started(),
        log.run(),
        log.in_run("run_end", {"reason": "done", "detail": "", "second_look": []}),
    )
    assert ended.run is not None and ended.run.ended_at is not None
    assert now_of(_service(), [ended]).states == {SESSION: "idle"}
    asking = replace(ended, question=_question_change().item)
    assert now_of(_service(carried=True), [asking]).states == {SESSION: "asking"}


def test_a_session_before_its_first_event_has_the_state_of_its_waiting_message() -> (
    None
):
    unstarted = new_fold(SESSION, Outside())
    assert now_of(_service(waiting=True), [unstarted]).states == {SESSION: "waiting"}
    assert now_of(_service(safe=True, waiting=True), [unstarted]).states == {
        SESSION: "kept"
    }
