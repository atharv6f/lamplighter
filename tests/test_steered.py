"""Which outside words count as ones you pointed a chat to."""

import pytest

from lamplighter.core.steered import is_steered
from lamplighter.ports import Event, JsonObject, JsonValue

LINK = "https://example.com/writing/guide"


def event(seq: int, kind: str, payload: JsonObject, cause: str | None = None) -> Event:
    return Event(
        session_id="chat-1",
        seq=seq,
        pos=seq,
        event_id=f"e{seq}",
        type=kind,
        v=1,
        at="2026-01-05T09:00:00.000000Z",
        payload=payload,
        run_id="run-1",
        step=None,
        duration_ms=None,
        cause=cause,
    )


def said(text: str, **more: JsonValue) -> Event:
    return event(1, "user_message", {"text": text, "sender": "you", **more})


def result_of(name: str, target: str = "", tainted: bool = True) -> list[Event]:
    return [
        event(2, "tool_intent", {"name": name, "target": target}),
        event(3, "tool_result", {"text": "Made up.", "tainted": tainted}, "e2"),
    ]


@pytest.mark.parametrize(
    ("words", "fetched"),
    [
        (f"Follow {LINK}.", LINK),
        ("Follow example.com/writing/guide", LINK),
        (f"Follow {LINK}", f"{LINK}/part-2"),
        ("Use github.com/made-up/letters", "https://github.com/made-up/letters"),
        (
            "Use https://github.com/made-up/letters/blob/main/SKILL.md",
            "https://raw.githubusercontent.com/made-up/letters/main/SKILL.md",
        ),
        (
            "Use (https://www.github.com/made-up/letters.git)",
            "https://api.github.com/repos/made-up/letters/contents",
        ),
    ],
)
def test_a_page_you_gave_the_link_of_is_yours(words: str, fetched: str) -> None:
    assert not is_steered([said(words), *result_of("web_fetch", fetched)])


@pytest.mark.parametrize(
    ("words", "fetched"),
    [
        ("Look up a guide.", LINK),
        (f"Follow {LINK}", "https://example.com/writing/guidelines"),
        (f"Follow {LINK}", "https://example.com.invalid/writing/guide"),
        (f"Follow {LINK}", "https://example.com/writing/guide/../../other"),
        (f"Follow {LINK}", "https://example.com@other.invalid/writing/guide"),
        ("Use github.com/made-up/letters", "https://github.com/made-up/other"),
    ],
)
def test_any_other_page_is_not(words: str, fetched: str) -> None:
    assert is_steered([said(words), *result_of("web_fetch", fetched)])


def test_your_skills_and_clean_results_lead_nowhere() -> None:
    for name in ("load_skill", "change_skill", "propose_skill", "read_output"):
        assert not is_steered([said("Sign it."), *result_of(name)])
    assert not is_steered([said("Look."), *result_of("web_search", tainted=False)])


@pytest.mark.parametrize("name", ["web_search", "gmail__get_message", "read_pages"])
def test_what_a_search_or_an_account_gave_is_not_yours(name: str) -> None:
    assert is_steered([said(f"See {LINK}"), *result_of(name, LINK)])


def test_a_result_of_no_known_call_is_not_yours() -> None:
    _, result = result_of("web_fetch", LINK)
    assert is_steered([said(f"See {LINK}"), result])


def test_a_forwarded_message_is_not_yours_and_names_no_page_of_yours() -> None:
    assert is_steered([said(f"See {LINK}", outside=True)])


@pytest.mark.parametrize(
    "start",
    [{"workspace": {"tainted": True}}, {"preloaded_sets": ["mail"]}],
    ids=["a copy others' words changed", "an account's tools from the start"],
)
def test_a_run_that_starts_with_outside_words_is_steered(start: JsonObject) -> None:
    assert is_steered([event(1, "run_started", start)])
    assert not is_steered([event(1, "run_started", {})])


def test_the_name_of_github_alone_points_to_no_page() -> None:
    page = "https://github.com/made-up/letters"
    assert is_steered([said("Is it on github.com?"), *result_of("web_fetch", page)])
