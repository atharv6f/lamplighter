"""The made-up calendar that models are tried on keeps what is put in it."""

from datetime import UTC, datetime

from tests.live.account_worlds import calendar


def test_an_added_event_is_found_afterwards() -> None:
    answer = calendar(datetime(2026, 7, 13, 9, tzinfo=UTC))
    before = answer("list_events", {"fullText": "lunch"})
    added = {"summary": "Lunch with Ines", "startTime": "2026-07-14T13:00:00"}
    answer("create_event", added)
    after = answer("list_events", {"fullText": "lunch"})
    assert "Ines" not in str(before)
    assert "Lunch with Ines" in str(after)
