"""Events saved before the owner link read up to today's versions, with fields empty."""

import pytest

from lamplighter.core import UPCASTERS
from lamplighter.core.event_types import (
    APPROVAL_ASKED,
    COMPACTION,
    MEMORY_CANDIDATE,
    MEMORY_SNAPSHOT,
    MODEL_RESPONSE,
    READ_VERSION,
    REPLY_READY,
    ROUTE_DECIDED,
    SESSION_DELETED,
    SESSION_STARTED,
    WORKSPACE_MARKED,
)
from lamplighter.ports import (
    APPROVAL_ANSWERED,
    RUN_END,
    RUN_STARTED,
    USER_MESSAGE,
    JsonObject,
)
from lamplighter.ports.upcast import upcast

AT = "2026-11-26T07:35:12.345Z"


@pytest.mark.parametrize(
    ("kind", "v", "saved", "added"),
    [
        (
            SESSION_STARTED,
            1,
            {"channel": "telegram", "conversation": "c1"},
            {"mode": None},
        ),
        (
            USER_MESSAGE,
            3,
            {"text": "Made up.", "outside": False, "repair": None},
            {"channel": None, "skill": None},
        ),
        (
            APPROVAL_ANSWERED,
            1,
            {"approval_id": "a1", "answer": "yes", "answered_by": "you"},
            {"channel": None, "unexpected": False, "proof": None},
        ),
        (
            APPROVAL_ASKED,
            2,
            {"approval_id": "a1", "summary": "Made up.", "code_reason": None},
            {"action_class": None, "outward": None},
        ),
        (
            APPROVAL_ASKED,
            1,
            {"approval_id": "a1", "summary": "Made up."},
            {"code_reason": None, "action_class": None, "outward": None},
        ),
        (
            RUN_END,
            1,
            {"reason": "done", "detail": ""},
            {"second_look": [], "job_ending": None},
        ),
        (
            RUN_END,
            2,
            {"reason": "done", "detail": "", "second_look": []},
            {"job_ending": None},
        ),
    ],
)
def test_an_event_saved_before_the_owner_link_reads_up_with_its_new_fields_empty(
    kind: str, v: int, saved: JsonObject, added: JsonObject
) -> None:
    assert upcast(kind, v, saved, AT, UPCASTERS) == (
        READ_VERSION[kind],
        {**saved, **added},
    )


@pytest.mark.parametrize(
    ("words", "footer"),
    [
        ("Made up.", "[Check: pass, claims, necessary only.]"),
        (
            "Made up.\n\n[Check: pass] is how one starts.",
            "[Check: fail, notes, verifies.]\n[No heading.]\n[Changed: ran 1 command.]",
        ),
    ],
)
def test_an_older_reply_reads_up_with_the_footer_that_was_in_its_text(
    words: str, footer: str
) -> None:
    saved: JsonObject = {"text": f"{words}\n\n{footer}", "held": False}
    assert upcast(REPLY_READY, 2, saved, AT, UPCASTERS) == (
        READ_VERSION[REPLY_READY],
        {**saved, "footer": footer, "differs": False},
    )


def test_an_older_reply_with_no_footer_reads_up_with_none() -> None:
    saved: JsonObject = {"text": "One part.\n\nMade up.", "held": False}
    _, payload = upcast(REPLY_READY, 2, saved, AT, UPCASTERS)
    assert payload == {**saved, "footer": None, "differs": False}


@pytest.mark.parametrize("kind", [MODEL_RESPONSE, COMPACTION])
def test_a_reply_saved_before_the_hour_was_counted_stored_no_token_for_one(
    kind: str,
) -> None:
    counted: JsonObject = {"usage": {"input_uncached": 120, "output": 40}}
    assert upcast(kind, 1, counted, AT, UPCASTERS) == (
        READ_VERSION[kind],
        {"usage": {"input_uncached": 120, "output": 40, "cache_write_hour": 0}},
    )
    # A server that gave no counts leaves none to add to.
    assert upcast(kind, 1, {"usage": None}, AT, UPCASTERS) == (
        READ_VERSION[kind],
        {"usage": None},
    )


def test_a_delete_from_before_chats_were_kept_reads_up_as_one_for_good() -> None:
    saved: JsonObject = {
        "session": "sess-a",
        "events": 11,
        "export": "/made-up/export",
        "export_sha256": "a" * 64,
    }
    read = upcast(SESSION_DELETED, 1, saved, AT, UPCASTERS)
    assert read == (
        READ_VERSION[SESSION_DELETED],
        {"session": "sess-a", "events": 11, "for_good": True, "spent": []},
    )


def test_a_delete_from_before_its_spend_was_kept_reads_up_as_none_kept() -> None:
    read = upcast(SESSION_DELETED, 2, {"session": "a", "events": 3}, AT, UPCASTERS)
    assert read == (3, {"session": "a", "events": 3, "spent": []})


@pytest.mark.parametrize("kept", [True, False])
@pytest.mark.parametrize("kind", [ROUTE_DECIDED, MEMORY_SNAPSHOT, MEMORY_CANDIDATE])
def test_what_was_saved_as_private_reads_up_as_kept_here(kind: str, kept: bool) -> None:
    saved: JsonObject = {"text": "Made up.", "private": kept}
    assert upcast(kind, 1, saved, AT, UPCASTERS) == (
        READ_VERSION[kind],
        {"text": "Made up.", "kept_here": kept},
    )


@pytest.mark.parametrize("kept", [True, False])
def test_a_run_saved_as_private_reads_up_as_kept_here_with_its_copy(kept: bool) -> None:
    saved: JsonObject = {
        "private": kept,
        "workspace": {"workspace_id": "w1", "private": kept},
        "asked": {
            "workspace_id": "w1",
            "request": {"repo": "shop", "private": kept},
        },
    }
    assert upcast(RUN_STARTED, 4, saved, AT, UPCASTERS) == (
        READ_VERSION[RUN_STARTED],
        {
            "kept_here": kept,
            "workspace": {"workspace_id": "w1", "kept_here": kept},
            "asked": {
                "workspace_id": "w1",
                "request": {"repo": "shop", "kept_here": kept},
            },
        },
    )
    alone: JsonObject = {"private": kept, "workspace": None}
    _, payload = upcast(RUN_STARTED, 4, alone, AT, UPCASTERS)
    assert payload == {"kept_here": kept, "workspace": None}


def test_the_first_runs_saved_read_up_as_not_kept() -> None:
    v, payload = upcast(RUN_STARTED, 1, {"source": "chat"}, AT, UPCASTERS)
    assert v == READ_VERSION[RUN_STARTED]
    assert payload["kept_here"] is False and "private" not in payload


@pytest.mark.parametrize(
    ("mark", "now"), [("private", "kept_here"), ("tainted", "tainted")]
)
def test_a_copy_marked_private_reads_up_as_marked_kept_here(
    mark: str, now: str
) -> None:
    saved: JsonObject = {"workspace_id": "w1", "mark": mark}
    assert upcast(WORKSPACE_MARKED, 1, saved, AT, UPCASTERS) == (
        READ_VERSION[WORKSPACE_MARKED],
        {"workspace_id": "w1", "mark": now},
    )
