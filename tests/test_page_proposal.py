"""What a page's button may propose, and the call it becomes."""

import json
from typing import Any

import pytest

from lamplighter.core.page_proposal import ProposalRefused, proposed_call
from lamplighter.ports import HandedCall, JsonObject, SendPlace

LEE = "lee@halyard.example"
EMAIL = {"to": [LEE], "subject": "Picnic", "text": "See you at noon."}
LUNCH = {"title": "Lunch", "start": "2026-03-02T12:00", "end": "2026-03-02T13:30"}


@pytest.mark.parametrize(
    ("place", "form", "service", "tool", "arguments"),
    [
        (
            "gmail",
            EMAIL,
            "gmail",
            "send_email",
            {"to": [LEE], "subject": "Picnic", "body": "See you at noon."},
        ),
        (
            "calendar",
            {**LUNCH, "where": "Quay 4", "notes": ""},
            "calendar",
            "add_event",
            {
                "summary": "Lunch",
                "startTime": "2026-03-02T12:00:00",
                "endTime": "2026-03-02T13:30:00",
                "location": "Quay 4",
            },
        ),
        (
            "notion",
            {"title": "Plan", "text": "Bread"},
            "notion",
            "create_page",
            {"pages": [{"properties": {"title": "Plan"}, "content": "Bread"}]},
        ),
        (
            "slack",
            {"channel": "C1", "text": "Done."},
            "slack",
            "send_message",
            {"channel_id": "C1", "message": "Done."},
        ),
    ],
)
def test_each_form_becomes_its_tools_call_with_no_account(
    place: SendPlace, form: Any, service: str, tool: str, arguments: JsonObject
) -> None:
    call = proposed_call(place, json.dumps(form))
    assert call == HandedCall(service, tool, arguments, account=None)


def test_one_address_need_not_be_a_list() -> None:
    call = proposed_call("gmail", json.dumps({**EMAIL, "to": LEE}))
    assert isinstance(call, HandedCall) and call.arguments["to"] == [LEE]


def test_whole_days_end_on_the_day_after_the_last() -> None:
    days = {"title": "Trip", "start": "2026-02-27", "end": "2026-02-28"}
    call = proposed_call("calendar", json.dumps(days))
    assert isinstance(call, HandedCall)
    assert call.arguments == {
        "summary": "Trip",
        "startTime": "2026-02-27T00:00:00",
        "endTime": "2026-03-01T00:00:00",
        "allDay": True,
    }


@pytest.mark.parametrize(
    ("place", "form", "why"),
    [
        ("google_drive", {"title": "x"}, "A page can use"),
        ("gmail", [EMAIL], "must be an object"),
        ("gmail", {**EMAIL, "bcc": ["spy@bad.example"]}, "gmail has no bcc"),
        ("gmail", {**EMAIL, "account": "work"}, "gmail has no account"),
        ("calendar", {**LUNCH, "attendees": [LEE]}, "calendar has no attendees"),
        ("gmail", {**EMAIL, "to": []}, "gmail needs to"),
        ("gmail", {**EMAIL, "to": [{"email": LEE}]}, "to must be a list"),
        ("gmail", {**EMAIL, "to": 7}, "to must be a list"),
        ("gmail", {**EMAIL, "to": f"{LEE}, ada@halyard.example"}, "to must be a list"),
        ("gmail", {**EMAIL, "subject": "Picnic\nBcc: x"}, "must be one line"),
        ("gmail", {**EMAIL, "text": ""}, "gmail needs text"),
        (
            "notion",
            {
                "title": "x",
                "text": 'See <page url="https://notion.example/1">it</page>',
            },
            "Notion's own page tag",
        ),
        ("gmail", {**EMAIL, "subject": 7}, "subject must be text"),
        ("calendar", {**LUNCH, "start": "noon"}, "must be written like"),
        ("calendar", {**LUNCH, "start": "2026-03-02T12:00Z"}, "must be written like"),
        ("calendar", {**LUNCH, "start": "2026-03-02"}, "must be written like"),
        ("calendar", {**LUNCH, "end": "2026-03-02T12:00"}, "end must be after"),
        (
            "calendar",
            {"title": "x", "start": "2026-03-02", "end": "2026-03-01"},
            "end is before",
        ),
        (
            "calendar",
            {"title": "x", "start": "9999-12-31", "end": "9999-12-31"},
            "must be written like",
        ),
    ],
)
def test_anything_else_is_refused_with_why(
    place: SendPlace, form: Any, why: str
) -> None:
    refused = proposed_call(place, json.dumps(form))
    assert isinstance(refused, ProposalRefused) and why in refused.why


@pytest.mark.parametrize(
    "text",
    [
        "",
        "{",
        "[" * 100_000,
        # Half of a letter, in a name and in words that are fine without it.
        json.dumps({**EMAIL, "\ud800": "1"}),
        json.dumps({**EMAIL, "text": "Bring a mat\udc00"}),
    ],
)
def test_what_is_no_form_at_all_is_refused(text: str) -> None:
    refused = proposed_call("gmail", text)
    assert isinstance(refused, ProposalRefused) and "must be an object" in refused.why
