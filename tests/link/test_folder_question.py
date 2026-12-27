"""A yes to a folder's question opens it, whole or only to read. Closing it again."""

from datetime import datetime
from pathlib import Path

import pytest

from lamplighter.adapters import made_up_signature
from lamplighter.adapters.sqlite import SqliteActStore
from lamplighter.app.link.disk_folders import ACTS as CLOSES
from lamplighter.app.link.disk_folders import DiskFolderParts, disk_folder_list
from lamplighter.app.link.sessions import ACTS
from lamplighter.core.signed_texts import question_text, read_only_text
from lamplighter.ports import (
    ActChange,
    ApprovalAsk,
    DiskFolder,
    Failure,
    Outbound,
    approval_code,
    utc_text,
)
from lamplighter.ports import owner_records as records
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

TAXES = "/Users/mira/Documents/Taxes"
YES = question_text("q1", SHOWN, EXPIRES_AT)
ONLY_TO_READ = read_only_text("q1", SHOWN, EXPIRES_AT)
TOUCH = records.PresenceProof(kind="presence", by="touch_id")


@pytest.fixture
def bench(tmp_path: Path) -> ChatBench:
    return chat_bench(tmp_path)


def _ask(bench: ChatBench, access: str | None = "change") -> None:
    log = Log()
    events = [log.started(), log.run(), log.asked_model()]
    reply = log.replied(CALL, OTHER)
    whole = None if access is None else {"folder": TAXES, "access": access}
    asked = log.question(
        reply.seq,
        code_reason="standing_change",
        action_class="irreversible",
        whole=whole,
        only_on_mac=True,
    )
    run(save_made(bench.log, *events, reply, asked))
    ask = ApprovalAsk("q1", "Open it?", "standing_change", EXPIRES_AT, True)
    out = Outbound(
        out_id="b" * 64,
        session_id=SESSION,
        kind="approval_request",
        text="Open it?",
        approval=ask,
    )
    assert not isinstance(run(bench.context.outbox.enqueue(out)), Failure)


def _answer(
    bench: ChatBench,
    proof: records.Proof | None = TOUCH,
    answer: records.Answer = "yes",
    read_only: bool | None = None,
    request_id: str = "req-answer",
) -> object:
    params = records.QuestionAnswerParams(
        question="q1",
        answer=answer,
        shown=SHOWN,
        proof=proof,
        read_only=read_only,
        request_id=request_id,
    )
    return run(bench.runner(ACTS).run("question.answer", params, CLIENT))


def _open(bench: ChatBench) -> list[tuple[str, str]]:
    found = run(disk_folder_list(bench.context, records.DiskFolderListParams()))
    assert not isinstance(found, Failure), found
    return [(folder.path, folder.access) for folder in found.folders]


def _opened_before(bench: ChatBench, *folders: DiskFolder) -> None:
    acts = SqliteActStore(bench.connection, bench.clock, 2_000)
    held = run(acts.save(None, ActChange(open_on_disk=folders)))
    assert not isinstance(held, Failure), held


def _waiting(bench: ChatBench) -> int:
    pending = run(bench.inbox.pending())
    assert not isinstance(pending, Failure), pending
    return len(pending)


def _refused(bench: ChatBench, found: object, reason: str) -> None:
    assert isinstance(found, Refusal), found
    assert found.reason == reason
    assert (_open(bench), _waiting(bench)) == ([], 0)


def _signed(text: str) -> records.Proof:
    signature = made_up_signature(PUBLIC_KEY, text)
    return records.SignatureProof(kind="signature", key=KEY_ID, signature=signature)


@pytest.mark.parametrize("access", ["read", "change"])
def test_your_yes_opens_what_was_asked_for(bench: ChatBench, access: str) -> None:
    _ask(bench, access)
    answer = _answer(bench)
    assert isinstance(answer, dict), answer
    assert f"'opens': {{'path': '{TAXES}', 'access': '{access}'}}" in str(answer)  # pyright: ignore[reportUnknownArgumentType]
    assert (_open(bench), _waiting(bench)) == ([(TAXES, access)], 1)
    [row] = _rows(bench)
    assert row.opened_at == utc_text(bench.clock.now())


def _rows(bench: ChatBench) -> tuple[DiskFolder, ...]:
    rows = run(bench.context.own.get(DiskFolderParts).store.all())
    assert not isinstance(rows, Failure), rows
    return rows


def test_you_can_open_it_only_to_read(bench: ChatBench) -> None:
    _ask(bench)
    assert isinstance(_answer(bench, read_only=True), dict)
    assert _open(bench) == [(TAXES, "read")]


def test_a_touch_to_read_is_never_made_into_one_to_change(bench: ChatBench) -> None:
    _ask(bench)
    bench.service.proofs = ENROLLED
    _refused(bench, _answer(bench, _signed(ONLY_TO_READ)), "proof_refused")
    whole = _answer(bench, _signed(YES), read_only=True, request_id="req-2")
    _refused(bench, whole, "proof_refused")
    less = _answer(bench, _signed(ONLY_TO_READ), read_only=True, request_id="req-3")
    assert isinstance(less, dict)
    assert _open(bench) == [(TAXES, "read")]


def test_a_no_a_code_and_a_late_yes_open_nothing(bench: ChatBench) -> None:
    _ask(bench)
    code = records.CodeProof(kind="code", code=approval_code("q1"))
    _refused(bench, _answer(bench, code), "proof_refused")
    _refused(bench, _answer(bench, None, request_id="req-2"), "proof_needed")
    # The question is still open: no lane has looked since its time ended.
    now = bench.clock.now()
    bench.clock.wall = datetime.fromisoformat(EXPIRES_AT)
    _refused(bench, _answer(bench, request_id="req-3"), "not_open")
    bench.clock.wall = now
    assert isinstance(_answer(bench, None, answer="no", request_id="req-4"), dict)
    assert _open(bench) == []


def test_only_to_read_goes_with_a_yes_to_a_folders_question(bench: ChatBench) -> None:
    _ask(bench, access=None)
    _refused(bench, _answer(bench, read_only=True), "bad_setting")


def test_a_yes_to_another_question_opens_nothing(bench: ChatBench) -> None:
    _ask(bench, access=None)
    assert isinstance(_answer(bench), dict)
    assert _open(bench) == []


def test_a_yes_takes_the_place_of_the_folder_in_another_spelling(
    bench: ChatBench,
) -> None:
    before = DiskFolder(TAXES.lower(), "read", utc_text(bench.clock.now()))
    _opened_before(bench, before)
    assert _open(bench) == [(TAXES.lower(), "read")]
    _ask(bench)
    assert isinstance(_answer(bench), dict)
    assert _open(bench) == [(TAXES, "change")]


def test_closing_a_folder_closes_the_one_around_it(bench: ChatBench) -> None:
    at = utc_text(bench.clock.now())
    around, inside = "/Users/mira/Documents", TAXES
    both = (DiskFolder(around, "change", at), DiskFolder(inside, "read", at))
    _opened_before(bench, *both)
    params = records.DiskFolderCloseParams(path=inside, request_id="req-close")
    closed = run(bench.runner(CLOSES).run("disk_folder.close", params, CLIENT))
    assert not isinstance(closed, Refusal | Failure)
    assert _open(bench) == []


def test_you_close_a_folder_by_its_path(bench: ChatBench) -> None:
    _ask(bench)
    assert isinstance(_answer(bench), dict)

    def closed(path: str, request_id: str) -> object:
        params = records.DiskFolderCloseParams(path=path, request_id=request_id)
        return run(bench.runner(CLOSES).run("disk_folder.close", params, CLIENT))

    refused = closed("/Users/mira/Documents", "req-other")
    assert isinstance(refused, Refusal) and refused.reason == "no_such"
    assert _open(bench) == [(TAXES, "change")]
    assert not isinstance(closed(TAXES, "req-close"), Refusal | Failure)
    assert _open(bench) == []
