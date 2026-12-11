"""Events saved before the owner link read up to today's versions, with fields empty."""

import pytest

from lamplighter.core import UPCASTERS
from lamplighter.core.event_types import APPROVAL_ASKED, READ_VERSION, SESSION_STARTED
from lamplighter.ports import APPROVAL_ANSWERED, RUN_END, USER_MESSAGE, JsonObject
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
            {"second_look": []},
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
