"""You change an open question from the app: what fits, and what a yes is bound to."""

from pathlib import Path
from typing import cast

import pytest

from lamplighter.app.link.question_answer import question_with_changes
from lamplighter.app.link.sessions import ACTS
from lamplighter.core.changed_call import changed_hash
from lamplighter.core.signed_texts import question_text
from lamplighter.ports import ChangedCall, ToolCallPart, from_stored
from lamplighter.ports import owner_records as records
from lamplighter.ports.json_value import JsonObject
from tests.link.chat_kit import CLIENT, ChatBench, chat_bench, run
from tests.link.feeds import save_made
from tests.link.made_events import SESSION, Log
from tests.link.test_question_answer import (
    ENROLLED,
    EXPIRES_AT,
    SHOWN,
    nothing_saved,
    put_in_outbox,
    refused,
    saved_presses,
    signature,
)

MAIL = ToolCallPart(
    id="call-1",
    name="gmail__save",
    arguments={
        "to": ["lee@halyard.example"],
        "subject": "Hello",
        "copies": 1,
        "plain": True,
        "extra": {"a": 1},
    },
)
SCHEMA: JsonObject = {
    "type": "object",
    "properties": {
        "to": {"type": "array", "items": {"type": "string"}, "minItems": 1},
        "subject": {"type": "string"},
        "copies": {"type": "integer", "maximum": 3},
    },
}
MAY_CHANGE: JsonObject = {
    "schema": SCHEMA,
    "accounts": [{"id": "gmail2", "app": "Gmail", "name": "Work", "address": None}],
}
STEP = f"{SESSION}/4/0"


@pytest.fixture
def bench(tmp_path: Path) -> ChatBench:
    """A chat whose run asks to save a mail."""
    return chat_bench(tmp_path)


def _asking(bench: ChatBench, strong: bool = False) -> None:
    log = Log()
    events = [log.started(), log.run(), log.asked_model()]
    reply = log.replied(MAIL)
    reason = "cannot_undo" if strong else None
    asked = log.question(reply.seq, may_change=MAY_CHANGE, code_reason=reason)
    run(save_made(bench.log, *events, reply, asked))
    put_in_outbox(bench, "q1", reason)


def _change(
    account: str | None = None, step: str = STEP, **texts: str
) -> records.CallChanges:
    arguments = tuple(
        records.ChangedArgument(name=name, text=text) for name, text in texts.items()
    )
    return records.CallChanges(step=step, arguments=arguments, account=account)


def _checked(
    bench: ChatBench, *changes: records.CallChanges, shown: str = SHOWN
) -> object:
    params = records.QuestionWithChangesParams(
        question="q1", shown=shown, changes=changes
    )
    return run(question_with_changes(bench.context, params))


def _yes(
    bench: ChatBench,
    shown: str,
    *changes: records.CallChanges,
    proof: records.Proof | None = None,
    answer: records.Answer = "yes",
) -> object:
    params = records.QuestionAnswerParams(
        question="q1",
        answer=answer,
        shown=shown,
        changes=changes,
        proof=proof,
        request_id="req-answer",
    )
    return run(bench.runner(ACTS).run("question.answer", params, CLIENT))


def test_a_question_says_how_its_change_may_be_changed(bench: ChatBench) -> None:
    _asking(bench)
    answered = _yes(bench, SHOWN)
    assert isinstance(answered, dict)
    question = cast(JsonObject, answered)["question"]
    assert isinstance(question, dict)
    assert question["may_change"] == [
        {
            "step": STEP,
            "arguments": [
                {"name": "copies", "form": "number"},
                {"name": "plain", "form": "yes_no"},
                {"name": "subject", "form": "text"},
                {"name": "to", "form": "lines"},
            ],
            "accounts": [
                {
                    "id": "gmail2",
                    "app": "Gmail",
                    "name": "Work",
                    "address": None,
                    "why": None,
                }
            ],
        }
    ]


def test_your_version_is_read_by_its_form_and_saved_with_your_yes(
    bench: ChatBench,
) -> None:
    _asking(bench)
    change = _change(
        account="gmail2",
        to="priya@halyard.example\n\n  sam@halyard.example ",
        subject="Hello",
        copies="2",
        plain="false",
    )
    checked = _checked(bench, change)
    assert isinstance(checked, records.QuestionWithChangesReturns), checked
    # A press needs no signature. The subject is as it was, so it is no change.
    saved = ChangedCall(
        0,
        {
            "to": ["priya@halyard.example", "sam@halyard.example"],
            "copies": 2,
            "plain": False,
        },
        "gmail2",
    )
    assert (checked.shown, checked.sign) == (changed_hash(SHOWN, (saved,)), None)
    nothing_saved(bench)
    assert isinstance(_yes(bench, checked.shown, change), dict)
    [press] = saved_presses(bench)
    assert press.changes == (saved,)


@pytest.mark.parametrize(
    "change",
    [
        _change(copies="4"),
        _change(copies="two"),
        _change(copies="NaN"),
        _change(copies="true"),
        _change(plain="maybe"),
        _change(to=""),
        _change(extra="{}"),
        _change(bcc="lee@halyard.example"),
        _change(account="gmail9"),
        _change(step=f"{SESSION}/4/1", subject="Hi"),
        _change(step="nowhere", subject="Hi"),
    ],
)
def test_what_does_not_fit_is_refused_and_saves_nothing(
    bench: ChatBench, change: records.CallChanges
) -> None:
    _asking(bench)
    refused(_checked(bench, change), "changes_do_not_fit")
    refused(_yes(bench, SHOWN, change), "changes_do_not_fit")
    nothing_saved(bench)


def test_one_change_named_twice_is_refused(bench: ChatBench) -> None:
    _asking(bench)
    twice = (_change(subject="A"), _change(subject="B"))
    refused(_checked(bench, *twice), "changes_do_not_fit")


def test_a_yes_is_to_your_version_and_never_to_the_other(bench: ChatBench) -> None:
    _asking(bench)
    change = _change(subject="Hi")
    # The hash of the question as asked, sent with changes, and the reverse.
    refused(_yes(bench, SHOWN, change), "changed_since_shown")
    checked = _checked(bench, change)
    assert isinstance(checked, records.QuestionWithChangesReturns)
    refused(_yes(bench, checked.shown), "changed_since_shown")
    refused(_yes(bench, checked.shown, _change(subject="Ho")), "changed_since_shown")
    refused(_checked(bench, change, shown=checked.shown), "changed_since_shown")
    nothing_saved(bench)


def test_a_no_takes_no_changes(bench: ChatBench) -> None:
    _asking(bench)
    refused(_yes(bench, SHOWN, _change(subject="Hi"), answer="no"), "bad_request")
    nothing_saved(bench)


def test_a_touch_signs_your_version(bench: ChatBench) -> None:
    _asking(bench, strong=True)
    bench.service.proofs = ENROLLED
    change = _change(subject="Hi")
    checked = _checked(bench, change)
    assert isinstance(checked, records.QuestionWithChangesReturns)
    assert checked.sign == question_text("q1", checked.shown, EXPIRES_AT)
    # A touch for the question as it was asked signs another text.
    refused(_yes(bench, checked.shown, change, proof=signature()), "proof_refused")
    nothing_saved(bench)
    assert checked.sign is not None
    signed = signature(checked.sign)
    assert isinstance(_yes(bench, checked.shown, change, proof=signed), dict)
    [press] = saved_presses(bench)
    assert press.proof is not None and press.proof.signed_text == checked.sign


def test_a_question_that_is_not_open_takes_no_changes(bench: ChatBench) -> None:
    refused(_checked(bench, _change(subject="Hi")), "not_open")


def test_a_press_saved_before_there_were_changes_reads_as_none() -> None:
    old: JsonObject = {"call_index": 0, "arguments": {}}
    assert from_stored(ChangedCall, old).account is None
