"""One touch on a question says yes to it and adds a rule for its command."""

from collections.abc import Sequence
from datetime import datetime
from pathlib import Path

import pytest

from lamplighter.adapters import made_up_signature
from lamplighter.app.config_record import read_draft
from lamplighter.app.draft_in_use import VersionStores
from lamplighter.app.link.rules import rule_list
from lamplighter.app.link.sessions import ACTS
from lamplighter.core import ProofsNow
from lamplighter.core.signed_texts import always_text, question_text
from lamplighter.ports import (
    ApprovalAsk,
    Failure,
    Inbound,
    Outbound,
    approval_code,
    rollout_state,
)
from lamplighter.ports import owner_records as records
from lamplighter.ports.json_value import JsonValue
from lamplighter.ports.owner_link import Refusal
from tests.link.chat_kit import CLIENT, ChatBench, chat_bench, run
from tests.link.feeds import save_made
from tests.link.made_events import SESSION, Log
from tests.link.test_project_question import CALL, OTHER
from tests.link.test_question_answer import (
    ENROLLED,
    EXPIRES_AT,
    KEY_ID,
    PUBLIC_KEY,
    SHOWN,
)
from tests.link.version_kit import put_in_use, rows_of
from tests.rollout_kit import SECOND, in_share

COMMAND = ("sips", "*")
ALWAYS = always_text("q1", SHOWN, EXPIRES_AT, COMMAND)
YES = question_text("q1", SHOWN, EXPIRES_AT)
TOUCH = records.PresenceProof(kind="presence", by="touch_id")


@pytest.fixture
def bench(tmp_path: Path) -> ChatBench:
    made = chat_bench(tmp_path)
    put_in_use(_stores(made))
    return made


def _stores(bench: ChatBench) -> VersionStores:
    return bench.context.own.get(VersionStores)


def _ask(
    bench: ChatBench, offered: Sequence[str] | None = COMMAND, **more: JsonValue
) -> None:
    log = Log()
    events = [log.started(), log.run(), log.asked_model()]
    reply = log.replied(CALL, OTHER)
    said: dict[str, JsonValue] = {
        "code_reason": "cannot_undo",
        "action_class": "irreversible",
        "always": None if offered is None else list(offered),
        **more,
    }
    asked = log.question(reply.seq, 0, **said)
    run(save_made(bench.log, *events, reply, asked))
    ask = ApprovalAsk("q1", "Run it?", "cannot_undo", EXPIRES_AT, True)
    out = Outbound(
        out_id="b" * 64,
        session_id=SESSION,
        kind="approval_request",
        text="Run it?",
        approval=ask,
    )
    assert not isinstance(run(bench.context.outbox.enqueue(out)), Failure)


def _answer(
    bench: ChatBench,
    proof: records.Proof | None = TOUCH,
    answer: records.Answer = "yes",
    request_id: str = "req-answer",
) -> object:
    params = records.QuestionAnswerParams(
        question="q1",
        answer=answer,
        shown=SHOWN,
        proof=proof,
        always=True,
        request_id=request_id,
    )
    return run(bench.runner(ACTS).run("question.answer", params, CLIENT))


def _waiting(bench: ChatBench) -> list[Inbound]:
    pending = run(bench.inbox.pending())
    assert not isinstance(pending, Failure), pending
    return [entry.inbound for entry in pending]


def _rules(bench: ChatBench) -> list[tuple[str, tuple[str, ...] | None]]:
    # The rules in force, with what each new one allows.
    found = run(rule_list(bench.context, records.RuleListParams()))
    assert not isinstance(found, Failure), found
    return [(rule.id, rule.command) for rule in found.rules]


def _edit(bench: ChatBench, text: str) -> None:
    settings = _stores(bench).settings
    settings.write_text(settings.read_text() + text)


def _signed(text: str) -> records.Proof:
    signature = made_up_signature(PUBLIC_KEY, text)
    return records.SignatureProof(kind="signature", key=KEY_ID, signature=signature)


def _refused(bench: ChatBench, found: object, reason: str) -> None:
    # Nothing is written either: a stray rule in the settings would stand in the
    # way of the next one.
    assert "always_sips" not in _stores(bench).settings.read_text()
    assert isinstance(found, Refusal), found
    assert found.reason == reason
    assert _waiting(bench) == [] and _rules(bench) == []


def test_the_rule_is_in_force_and_the_yes_waits_for_the_lane(bench: ChatBench) -> None:
    _ask(bench)
    assert isinstance(_answer(bench), dict)
    assert _rules(bench) == [("always_sips", COMMAND)]
    (press,) = _waiting(bench)
    assert (press.answer, press.approval_id) == ("yes", "q1")
    draft = read_draft(_stores(bench).settings)
    assert not isinstance(draft, str), draft


def test_a_signature_is_over_the_rule_too(bench: ChatBench) -> None:
    _ask(bench)
    bench.service.proofs = ENROLLED
    # A touch for this one time never becomes a rule.
    _refused(bench, _answer(bench, _signed(YES)), "proof_refused")
    assert isinstance(_answer(bench, _signed(ALWAYS), request_id="req-2"), dict)
    (press,) = _waiting(bench)
    assert press.proof is not None and press.proof.signed_text == ALWAYS
    assert _rules(bench) == [("always_sips", COMMAND)]


def test_a_code_or_no_proof_adds_no_rule(bench: ChatBench) -> None:
    _ask(bench)
    code = records.CodeProof(kind="code", code=approval_code("q1"))
    _refused(bench, _answer(bench, code), "proof_refused")
    _refused(bench, _answer(bench, None, request_id="req-2"), "proof_needed")


def test_a_rule_takes_your_presence_where_the_call_takes_a_press(
    bench: ChatBench,
) -> None:
    _ask(bench, sensitive=False)
    _refused(bench, _answer(bench, None), "proof_needed")
    bench.service.proofs = ProofsNow(asked_at="never")
    assert isinstance(_answer(bench, None, request_id="req-2"), dict)
    assert _rules(bench) == [("always_sips", COMMAND)]


def test_always_goes_only_with_a_yes_to_a_question_that_offers_it(
    bench: ChatBench,
) -> None:
    _ask(bench)
    _refused(bench, _answer(bench, answer="no"), "bad_setting")


def test_a_question_that_does_not_offer_it_adds_no_rule(bench: ChatBench) -> None:
    _ask(bench, offered=None)
    _refused(bench, _answer(bench), "bad_setting")


def test_a_program_off_the_list_since_it_was_offered_adds_no_rule(
    bench: ChatBench,
) -> None:
    _ask(bench, offered=("cp", "*"))
    _refused(bench, _answer(bench), "bad_setting")


def test_a_touch_that_comes_too_late_adds_no_rule(bench: ChatBench) -> None:
    # The question is still open: no lane has looked since its time ended.
    _ask(bench)
    bench.clock.wall = datetime.fromisoformat(EXPIRES_AT)
    _refused(bench, _answer(bench), "not_open")


OTHER_EDIT = (
    '\n[[policy.rules]]\nid = "by_hand"\ndecision = "deny"\ntool = "web_search"\n'
)
SAME_RULE = (
    '\n[[policy.rules]]\nid = "always_sips"\ndecision = "allow"\ntool = "shell"\n'
    'command = ["sips", "*"]\n'
)


def test_your_other_edits_are_not_put_in_use_by_this_touch(bench: ChatBench) -> None:
    _ask(bench)
    _edit(bench, OTHER_EDIT)
    bench.service.proofs = ENROLLED
    _refused(bench, _answer(bench, _signed(ALWAYS)), "bad_setting")
    # A touch that came to nothing is not counted as one of the key's.
    assert bench.service.keys_used == []


def test_an_answer_sent_again_after_a_kill_finds_the_rule_it_wrote(
    bench: ChatBench,
) -> None:
    # The kill came once the settings file was written, before it was in use.
    _ask(bench)
    _edit(bench, SAME_RULE)
    assert isinstance(_answer(bench), dict)
    assert _rules(bench) == [("always_sips", COMMAND)]
    assert len(_waiting(bench)) == 1


def test_a_kill_after_the_rule_was_in_use_still_saves_the_yes(bench: ChatBench) -> None:
    _ask(bench)
    _edit(bench, SAME_RULE)
    put_in_use(_stores(bench))
    assert isinstance(_answer(bench), dict)
    assert _rules(bench) == [("always_sips", COMMAND)]
    assert len(_waiting(bench)) == 1


def test_a_touch_that_cannot_be_counted_adds_no_rule(bench: ChatBench) -> None:
    _ask(bench)
    bench.service.key_file_fails = Failure(
        kind="unavailable", effect="none", message="made up", source="KeyFile/test"
    )
    bench.service.proofs = ENROLLED
    assert isinstance(_answer(bench, _signed(ALWAYS)), Failure)
    assert _waiting(bench) == [] and _rules(bench) == []


def test_a_version_being_tried_is_not_ended_by_this_touch(bench: ChatBench) -> None:
    _ask(bench)
    active = rollout_state(rows_of(_stores(bench))).active
    assert active is not None
    for row in in_share(SECOND, active)[1:]:
        assert run(_stores(bench).rollout.append(row)) is None
    _refused(bench, _answer(bench), "bad_setting")
    assert rollout_state(rows_of(_stores(bench))).rollout is not None
