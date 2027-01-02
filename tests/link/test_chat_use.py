"""What a chat and one answer took, as their Details show it."""

import asyncio
from dataclasses import replace
from pathlib import Path
from typing import Any, cast

import pytest

from lamplighter.app.link.artifacts import ArtifactParts
from lamplighter.app.link.chat_use import usage_answer, usage_chat
from lamplighter.core.link import chat_use
from lamplighter.core.link.chat_use import sources_of
from lamplighter.core.link.marked_text import marked
from lamplighter.ports import ArtifactHead, ArtifactLibrary, Event, Failure, JsonObject
from lamplighter.ports import owner_records as records
from tests.link.version_kit import VersionLink, in_use_link, refused, version_link
from tests.port_counter import STORE_FAILURE
from tests.run_history import AT, SESSION, History, call

HELPER = "sess-helper"


def at_second(event: Event, second: int) -> Event:
    return replace(event, at=f"2026-11-26T07:36:{second:02d}.000Z")


def chat(link: VersionLink, session: str = SESSION) -> records.UsageChatReturns:
    asked = records.UsageChatParams(session=session)
    found = asyncio.run(usage_chat(link.context, asked))
    assert isinstance(found, records.UsageChatReturns), found
    return found


def answer(link: VersionLink, run: str) -> records.UsageAnswerReturns:
    asked = records.UsageAnswerParams(run=run)
    found = asyncio.run(usage_answer(link.context, asked))
    assert isinstance(found, records.UsageAnswerReturns), found
    return found


def paid(history: History, cost: int | None, seconds: int, *parts: Any) -> None:
    history.request()
    asked = history.events[-1]
    named = {**asked.payload, "model_name": "frontier"}
    history.events[-1] = replace(asked, payload=named)
    reason = "tool_calls" if parts else "end"
    history.reply(*parts, reason=reason, cost=cost, duration_ms=seconds * 1_000)


def spread(events: list[Event], start: int) -> list[Event]:
    """Give the events two seconds apart, so no two calls share their time."""
    return [at_second(event, start + 2 * place) for place, event in enumerate(events)]


def two_answers(link: VersionLink) -> None:
    """Save a chat of two answers, whose first had a helper that cost money too."""
    history = History()
    look = call("c1", "explore", task="Look")
    history.start("Where are the boats?", "m1", "run-1", code_revision="made-up")
    paid(history, 1_000, 2, look)
    history.intent(look, "read", "boats")
    history.result(look, duration_ms=1_000)
    paid(history, 500, 1)
    history.end()
    history.start("And the cars?", "m2", "run-2", code_revision="made-up")
    paid(history, None, 1)
    history.end()
    link.saved(spread(history.events, 0))
    helper = History(HELPER)
    parent = {"session_id": SESSION, "run_id": "run-1"}
    helper.start("Look", "m3", "run-3", code_revision="made-up")
    first = helper.events[0]
    assert first.type == "session_started"
    helper.events[0] = replace(first, payload={**first.payload, "parent": parent})
    paid(helper, 70, 9)
    link.saved(spread(helper.events, 0))


def test_a_chat_shows_all_its_answers_took_and_each_one_s_cost(
    tmp_path: Path,
) -> None:
    link = in_use_link(tmp_path)
    two_answers(link)
    found = chat(link)
    # The helper's money is the first answer's. Its nine seconds are inside the
    # call that started it, so they are not added.
    assert found.totals == records.UseTotals(
        cost=1_570, unpriced_calls=1, work_ms=5_000, waited_ms=0, models=("frontier",)
    )
    told = [
        (each.run, each.said.text, each.cost, each.unpriced_calls, each.work_ms)
        for each in found.answers
    ]
    assert told == [
        ("run-2", "And the cars?", 0, 1, 1_000),
        ("run-1", "Where are the boats?", 1_570, 0, 4_000),
    ]
    assert found.more == 0


def test_an_answer_shows_where_its_time_went_longest_first(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    two_answers(link)
    found = answer(link, "run-1")
    assert found.said.text == "Where are the boats?"
    assert found.totals.cost == 1_570
    assert found.steps == (
        records.UseStep(label=None, tool=None, count=2, ms=3_000),
        records.UseStep(label="looked_into", tool="explore", count=1, ms=1_000),
    )
    assert sum(step.ms for step in found.steps) == found.totals.work_ms


def test_only_the_newest_answers_of_a_long_chat_are_listed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    link = in_use_link(tmp_path)
    two_answers(link)
    monkeypatch.setattr(chat_use, "MOST_ANSWERS", 1)
    monkeypatch.setattr("lamplighter.app.link.chat_use.MOST_ANSWERS", 1)
    found = chat(link)
    assert [each.run for each in found.answers] == ["run-2"]
    assert (found.more, found.totals.cost) == (1, 1_570)


def test_what_was_never_saved_is_refused(tmp_path: Path) -> None:
    link = in_use_link(tmp_path)
    context = link.context
    refused(
        asyncio.run(usage_chat(context, records.UsageChatParams(session="none"))),
        "no_such",
    )
    refused(
        asyncio.run(usage_answer(context, records.UsageAnswerParams(run="none"))),
        "no_such",
    )


# What it made.

NOTES, PLAN, GONE = (f"a-{n:012x}" for n in range(3))


def saves(history: History, call_id: str, artifact: str, what: str) -> None:
    """Add a call that saved an artifact, and the result that names it."""
    made = call(call_id, "make_artifact", type="document")
    paid(history, 10, 1, made)
    history.intent(made, "write", "document")
    history.result(made, duration_ms=10)
    last = history.events[-1]
    named: JsonObject = {"id": artifact, "version": 1, "what": what}
    history.events[-1] = replace(last, payload={**last.payload, "artifact": named})


def makes(link: VersionLink) -> None:
    """Save a chat that made three artifacts in two answers and changed another."""
    history = History()
    history.start("Write up the boats", "m1", "run-1", code_revision="made-up")
    saves(history, "c1", NOTES, "made")
    saves(history, "c2", GONE, "made")
    paid(history, 10, 1)
    history.end()
    history.start("And a plan", "m2", "run-2", code_revision="made-up")
    saves(history, "c3", PLAN, "made")
    saves(history, "c4", NOTES, "changed")
    paid(history, 10, 1)
    history.end()
    link.saved(spread(history.events, 0))


class Titles:
    """An artifact library that knows titles only. The last one was deleted."""

    def __init__(self) -> None:
        self.failure: Failure | None = None

    async def head(self, artifact_id: str) -> ArtifactHead | None | Failure:
        if self.failure is not None:
            return self.failure
        return ArtifactHead(
            artifact_id=artifact_id,
            type="document",
            title={NOTES: "The boats", PLAN: "The plan"}.get(artifact_id, ""),
            kept_here=False,
            outside=artifact_id == PLAN,
            version=1,
            made_at=AT,
            changed_at=AT,
            deleted_at=AT if artifact_id == GONE else None,
        )


def test_a_chat_and_an_answer_name_what_they_made_and_not_what_they_changed(
    tmp_path: Path,
) -> None:
    titles = Titles()
    library = cast(ArtifactLibrary, titles)
    link = version_link(tmp_path, more=[ArtifactParts(library)])
    link.draft_put_in_use()
    makes(link)
    notes = records.UseCreated(artifact=NOTES, title=marked("The boats", "model"))
    # Its words may be another's, so the title is marked as theirs.
    plan = records.UseCreated(artifact=PLAN, title=marked("The plan", "outside"))
    assert chat(link).created == (notes, plan)
    assert answer(link, "run-1").created == (notes,)
    assert answer(link, "run-2").created == (plan,)
    titles.failure = STORE_FAILURE
    asked = records.UsageChatParams(session=SESSION)
    assert asyncio.run(usage_chat(link.context, asked)) is STORE_FAILURE


# Where it read from.


def step(tool: str, label: str, target: str, **more: Any) -> records.StepItem:
    plain = records.StepItem(
        id=f"{tool}/{target}",
        run="run-1",
        at=AT,
        step=1,
        tool=tool,
        label=label,
        target=marked(target, "outside"),
        action_class="read",
        outward=False,
        decision="allow",
        rule="",
        rule_reason=marked("", "harness"),
        state="done",
        read_outside=False,
        flagged=False,
    )
    return replace(plain, **more)


def test_sources_are_told_by_site_file_and_account() -> None:
    page = "https://brightwater.example/posts/"
    mail = "gmail2__get_thread"
    steps = (
        step("web_fetch", "read_web_page", page + "1"),
        step(mail, "read_email", mail, id="first"),
        step("web_fetch", "read_web_page", page + "2"),
        # The same page again is no second page.
        step("web_fetch", "read_web_page", page + "2"),
        # An account's step says only its tool, so each is one more read.
        step(mail, "read_email", mail, id="second"),
        step("read_file", "read_file", "notes/tea.md"),
        step("github__get_issue", "used_tool", "github__get_issue"),
    )
    found = sources_of(steps, {"gmail2": "Gmail: Personal"})
    assert [(each.label, each.name.text, each.count) for each in found] == [
        ("read_web_page", "brightwater.example", 2),
        ("read_email", "Gmail: Personal", 2),
        ("read_file", "notes/tea.md", 1),
        # An account that is gone goes by its app.
        ("used_tool", "Github", 1),
    ]
    assert [each.name.source for each in found] == [
        "outside",
        "harness",
        "outside",
        "harness",
    ]


def test_what_read_nothing_is_no_source() -> None:
    steps = (
        step("web_fetch", "read_web_page", "https://a.example/", state="failed"),
        step("shell", "ran_command", "."),
        step("gmail__search_threads", "searched_mail", "gmail__search_threads"),
        step("notion__edit", "used_tool", "x", action_class="reversible"),
        replace(step("read_file", "read_file", "x"), target=None),
    )
    assert sources_of(steps, {}) == ()
