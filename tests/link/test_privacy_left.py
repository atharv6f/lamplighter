"""What left this Mac, read from the log: model calls and outward tool calls."""

import asyncio
import dataclasses
from pathlib import Path
from typing import Any, cast

import pytest

from lamplighter.adapters.browser.entries import open_reader
from lamplighter.adapters.builtin_tools.provider import builtin_entries
from lamplighter.adapters.coding_tools import PUSH_BRANCH
from lamplighter.app.link import privacy_left as privacy_left_file
from lamplighter.app.link.outward_left import PROVIDER_NOT_RECORDED, outward_left
from lamplighter.app.link.privacy_left import privacy_left
from lamplighter.ports import (
    DeliveryReceipt,
    EventLog,
    Failure,
    Outbound,
    Outbox,
    SentRow,
    out_id_for,
)
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import (
    OutwardEntry,
    OutwardKind,
    PrivacyLeftParams,
    PrivacyLeftReturns,
)
from tests.builtin_kit import settings_for
from tests.link.version_kit import VersionLink, version_link
from tests.run_history import AT, History
from tests.test_browser_run_lines import SETTINGS as BROWSER

# The run's events are all saved at this time.
BEFORE, AFTER = "2026-11-26T07:00:00.000Z", "2026-11-26T08:00:00.000Z"


def asked(history: History, provider: str, kind: str = "model_request") -> None:
    payload = {"model_name": "made-up", "provider": provider, "size_bytes": 4_200}
    history.add(kind, payload)


def intent(history: History, call_id: str, name: str, **fields: Any) -> None:
    payload = {
        "call_id": call_id,
        "name": name,
        "action_class": "read",
        "outward": True,
        "seen_by_others": True,
        "decision": "allow",
        "rule_id": "allow_read",
        **fields,
    }
    history.add("tool_intent", payload)


def result(history: History, call_id: str, **fields: Any) -> None:
    history.add("tool_result", {"call_id": call_id, "text": "Made up.", **fields})


def found(history: History) -> list[tuple[OutwardKind, str]]:
    lefts = sorted(outward_left(history.events), key=lambda left: left.key)
    return [(left.entry.outward_kind, left.entry.to) for left in lefts]


# The account of one log.


def test_a_paid_model_call_left_with_its_size_and_a_local_one_did_not() -> None:
    history = History().start()
    asked(history, "anthropic")
    asked(history, "openai_chat")
    asked(history, "anthropic", "compaction_request")
    lefts = list(outward_left(history.events))
    assert [left.entry.to for left in lefts] == ["anthropic", "anthropic"]
    first = history.events[-3]
    assert lefts[0].entry == OutwardEntry(
        at=AT,
        outward_kind="model_call",
        to="anthropic",
        changes=False,
        session=first.session_id,
        run="run-1",
        step=first.event_id,
        count=1,
        bytes=4_200,
    )


def test_a_model_call_saved_before_requests_named_their_provider_is_counted() -> None:
    history = History().start()
    history.add("model_request", {"model_name": "made-up"})
    assert found(history) == [("model_call", PROVIDER_NOT_RECORDED)]


def test_a_page_read_names_its_site_and_the_rule_that_allowed_it() -> None:
    history = History().start()
    intent(history, "c1", "web_fetch", target="https://example.com/a?b=c")
    result(history, "c1")
    (left,) = outward_left(history.events)
    assert (left.entry.outward_kind, left.entry.to) == ("page_read", "example.com")
    assert left.entry.rule == "allow_read"


def test_a_search_went_to_a_search_service_and_its_query_is_not_the_place() -> None:
    history = History().start()
    intent(history, "c1", "web_search", target="how tall is the made-up tower")
    assert found(history) == [("web_search", "web search service")]


def test_each_kind_is_told_by_the_tool_and_its_target() -> None:
    history = History().start()
    intent(history, "c1", "mail__search", target="mail__search/made-up")
    intent(history, "c2", "push_branch", target="origin/made-up-branch")
    intent(history, "c3", "browser_type", target="browser:e7")
    intent(history, "c4", "browser_follow", target="browser:e3")
    assert found(history) == [
        ("connector_call", "mail"),
        ("push", "origin/made-up-branch"),
        ("other", "browser:e7"),
        ("page_read", "browser:e3"),
    ]


def test_an_intent_saved_before_intents_held_a_target_names_the_tool() -> None:
    history = History().start()
    intent(history, "c1", "web_fetch")
    assert found(history) == [("page_read", "web_fetch")]


def test_a_call_that_never_started_did_not_leave() -> None:
    history = History().start()
    intent(history, "c1", "web_fetch", target="https://example.com")
    result(history, "c1", is_error=True, harness="not_run")
    assert found(history) == []


def test_a_read_run_again_after_a_kill_counts_both_tries() -> None:
    # Either try may have sent before the kill.
    history = History().start()
    intent(history, "c1", "web_fetch", target="https://example.com")
    intent(history, "c1", "web_fetch", target="https://example.com")
    assert found(history) == [("page_read", "example.com")] * 2


def test_a_call_that_stays_here_or_starts_a_helper_is_not_counted() -> None:
    history = History().start()
    intent(history, "c1", "read_file", target="notes.md", outward=False)
    intent(history, "c2", "read_pages", sub_run={"task": "Made up."})
    assert found(history) == []


def test_every_outward_tool_of_this_repo_is_counted_as_its_kind(
    tmp_path: Path,
) -> None:
    # The tools' own lists, so a new outward tool cannot be left out unseen.
    history = History().start()
    tools = (
        *builtin_entries(settings_for(tmp_path), (), True),
        *open_reader(BROWSER, None),
    )
    names = [entry.spec.name for entry in tools if entry.outward] + [PUSH_BRANCH]
    for place, name in enumerate(names):
        intent(history, f"c{place}", name, target="made-up")
    kinds = dict(zip(names, (kind for kind, _ in found(history)), strict=True))
    assert kinds == {
        "web_fetch": "page_read",
        "web_search": "web_search",
        "browser_back": "page_read",
        "browser_follow": "page_read",
        "browser_open": "page_read",
        "browser_press": "other",
        "browser_type": "other",
        "push_branch": "push",
    }


# The call.


def link_with(tmp_path: Path, history: History) -> VersionLink:
    link = version_link(tmp_path)
    link.saved(history.events)
    return link


def left(link: VersionLink, **given: Any) -> PrivacyLeftReturns | Refusal | Failure:
    period: dict[str, Any] = {"from_": BEFORE, "to": AFTER, **given}
    params = PrivacyLeftParams(**period)
    return asyncio.run(privacy_left(link.context, params))


def page(link: VersionLink, **given: Any) -> PrivacyLeftReturns:
    got = left(link, **given)
    assert isinstance(got, PrivacyLeftReturns), got
    return got


def three_kinds() -> History:
    history = History().start()
    asked(history, "anthropic")
    intent(history, "c1", "web_fetch", target="https://example.com")
    result(history, "c1")
    asked(history, "anthropic")
    sent = {"target": "mail__send/made-up", "action_class": "external_message"}
    intent(history, "c2", "mail__send", **sent)
    return history


def sums(got: PrivacyLeftReturns) -> list[tuple[str, str, bool, int]]:
    return [(s.outward_kind, s.to, s.changes, s.count) for s in got.sums]


def test_the_period_s_entries_come_newest_first_with_their_sums(
    tmp_path: Path,
) -> None:
    got = page(link_with(tmp_path, three_kinds()))
    assert [entry.outward_kind for entry in got.entries] == [
        "connector_call",
        "model_call",
        "page_read",
        "model_call",
    ]
    assert sums(got) == [
        ("model_call", "anthropic", False, 2),
        ("connector_call", "mail", True, 1),
        ("page_read", "example.com", False, 1),
    ]
    assert got.next is None
    assert got.at_pos == len(three_kinds().events)


def test_a_period_counts_from_its_start_up_to_but_not_its_end(
    tmp_path: Path,
) -> None:
    link = link_with(tmp_path, three_kinds())
    assert page(link, to=AT).entries == ()
    assert len(page(link, from_=AT).entries) == 4


def test_looking_in_an_account_is_summed_apart_from_changing_something_there(
    tmp_path: Path,
) -> None:
    history = History().start()
    for number in range(3):
        intent(history, f"look-{number}", "mail__search", target="mail__search/made-up")
    intent(history, "send", "mail__send", action_class="external_message")
    got = page(link_with(tmp_path, history))
    assert sums(got) == [
        ("connector_call", "mail", False, 3),
        ("connector_call", "mail", True, 1),
    ]


def test_only_the_kinds_asked_are_given_and_summed(tmp_path: Path) -> None:
    got = page(link_with(tmp_path, three_kinds()), kinds=("model_call",))
    assert [entry.outward_kind for entry in got.entries] == ["model_call"] * 2
    assert sums(got) == [("model_call", "anthropic", False, 2)]


def test_pages_follow_one_another_and_the_sums_are_the_period_s(
    tmp_path: Path,
) -> None:
    link = link_with(tmp_path, three_kinds())
    first = page(link, limit=3)
    assert len(first.entries) == 3 and first.next is not None
    second = page(link, limit=3, cursor=first.next)
    assert [*first.entries, *second.entries] == list(page(link).entries)
    assert second.next is None
    assert first.sums == second.sums == page(link).sums


def test_a_bad_period_or_cursor_is_refused(tmp_path: Path) -> None:
    link = link_with(tmp_path, three_kinds())
    for given in (
        {"to": "not a time"},
        {"from_": AFTER, "to": BEFORE},
        {"limit": 0},
        {"cursor": "abc"},
        {"cursor": "2026-11-26T07:00:00.000Z nowhere:1"},
    ):
        got = left(link, **given)
        assert isinstance(got, Refusal) and got.reason == "bad_request", given


class HeadAt:
    """The link's log, whose head is said to be `pos`, as if later events came after."""

    def __init__(self, log: EventLog, pos: int) -> None:
        self._log = log
        self._pos = pos

    async def head(self) -> int | Failure:
        return self._pos

    def __getattr__(self, name: str) -> Any:
        return getattr(self._log, name)


def test_the_log_is_read_in_batches(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(privacy_left_file, "_READ_BATCH", 2)
    assert len(page(link_with(tmp_path, three_kinds())).entries) == 4


def test_the_log_is_read_only_up_to_its_head(tmp_path: Path) -> None:
    link = link_with(tmp_path, three_kinds())
    # Read at the head just after the page read: the calls after it wait
    # for the next call.
    page_read = next(e for e in three_kinds().events if e.type == "tool_result")
    link.context = dataclasses.replace(
        link.context, log=cast(EventLog, HeadAt(link.context.log, page_read.pos))
    )
    got = page(link)
    assert [entry.outward_kind for entry in got.entries] == ["page_read", "model_call"]
    assert got.at_pos == page_read.pos


def sent(link: VersionLink, seq: int, channel: str | None) -> None:
    """Send a reply of `sess-a` by `channel`, as the sender marks it."""
    outbox = link.context.outbox
    out = Outbound(
        out_id=out_id_for("sess-a", seq), session_id="sess-a", kind="reply", text="Hi."
    )
    assert asyncio.run(outbox.enqueue(out)) is None
    assert asyncio.run(outbox.start_send(out.out_id)) is None
    ids = (f"{seq}",) if channel is not None else ()
    receipt = DeliveryReceipt(at=AT, channel=channel, native_ids=ids)
    assert asyncio.run(outbox.mark_sent(out.out_id, receipt)) is None


def test_a_message_to_your_phone_left_and_one_the_mac_showed_did_not(
    tmp_path: Path,
) -> None:
    link = link_with(tmp_path, History().start())
    sent(link, 1, "telegram")
    sent(link, 2, "mac")
    sent(link, 3, None)
    got = page(link)
    assert got.entries == (
        OutwardEntry(
            at=AT,
            outward_kind="phone_message",
            to="telegram",
            changes=False,
            session="sess-a",
            count=1,
        ),
    )
    assert [(s.outward_kind, s.count) for s in got.sums] == [("phone_message", 1)]


def test_pages_run_through_the_log_and_the_outbox_alike(tmp_path: Path) -> None:
    link = link_with(tmp_path, three_kinds())
    sent(link, 1, "telegram")
    sent(link, 2, "telegram")
    whole = page(link)
    assert len(whole.entries) == 6
    # Sent in the same instant as the run's events: the outbox's come
    # after the log's, and every key is still its own.
    assert [e.outward_kind for e in whole.entries[:2]] == ["phone_message"] * 2
    seen: list[OutwardEntry] = []
    cursor = None
    while True:
        got = page(link, limit=1, cursor=cursor)
        seen += got.entries
        if got.next is None:
            break
        cursor = got.next
    assert seen == list(whole.entries)


class SentFails:
    """The link's outbox, whose read of what was sent fails."""

    def __init__(self, outbox: Outbox) -> None:
        self._outbox = outbox

    async def sent_between(self, start: str, end: str) -> tuple[SentRow, ...] | Failure:
        return Failure(kind="unavailable", effect="none", message="x", source="t")

    def __getattr__(self, name: str) -> Any:
        return getattr(self._outbox, name)


def test_a_failed_outbox_read_is_given_back(tmp_path: Path) -> None:
    link = link_with(tmp_path, three_kinds())
    outbox = cast(Outbox, SentFails(link.context.outbox))
    link.context = dataclasses.replace(link.context, outbox=outbox)
    assert isinstance(left(link), Failure)
