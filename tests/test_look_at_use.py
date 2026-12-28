"""The `look_at_use` tool: what it tells of your own use, and what the app draws."""

import asyncio
from dataclasses import replace
from pathlib import Path
from typing import cast
from zoneinfo import ZoneInfo

from lamplighter.adapters.sqlite import SqliteFolderStore
from lamplighter.app.look_at_use import LOOK_AT_USE, UNCOUNTED, LookAtUse
from lamplighter.core.link.use_tally import OwnUse
from lamplighter.ports import (
    RUN_STARTED,
    Asker,
    EventLog,
    Failure,
    JsonValue,
    LeftOut,
    Plan,
    ToolResult,
    side_log_id,
)
from tests.job_tools_kit import JobsBench
from tests.link.use_log import ReadOnlyLog
from tests.span_kit import MadeUpLog, tool_call


def two_chats(outside: bool = False) -> MadeUpLog:
    log = MadeUpLog()
    for session, title, seconds in (("sess-a", "Tea list", 4), ("sess-b", None, 2)):
        log.add(session, None, "session_started", {"channel": "terminal"})
        if title is not None:
            named = {"session": session, "name": title, "folder": None}
            log.add(side_log_id(session), None, "session_named", named)
        run = log.run(session, f"run-{session}")
        run.start()
        first = log.events[-1]
        said = {"text": "Which boat?", "outside": outside, "job_id": None}
        log.events[-1] = replace(first, payload=said)
        run.request(label="Opus")
        reply = tool_call("c1", "shell")
        run.reply(reply, reason="tool_calls", cost=500, duration_ms=seconds * 1_000)
        run.end()
    return log


def tool(folder: Path, log: ReadOnlyLog, asker: Asker = "run") -> LookAtUse:
    bench = JobsBench(folder)
    return LookAtUse(
        OwnUse(cast(EventLog, log)),
        bench.saved,
        SqliteFolderStore(bench.connection),
        bench.clock,
        lambda: ZoneInfo("UTC"),
        asker,
    )


def asked(of: LookAtUse, **arguments: JsonValue) -> ToolResult:
    found = asyncio.run(of.call(LOOK_AT_USE, arguments))
    assert isinstance(found, ToolResult), found
    return found


def test_a_count_is_told_and_drawn_with_the_same_numbers(tmp_path: Path) -> None:
    look = tool(tmp_path, ReadOnlyLog(two_chats().events))
    found = asked(look, count="work_time", by="chat")
    assert found.effect == "none" and not found.is_error and found.clean
    assert "Tea list [sess-a]: 4.0 s" in found.text
    assert found.use is not None
    assert [(row.label, row.amount) for row in found.use.rows] == [
        ("Tea list", 4_000),
        ("Which boat?", 2_000),
    ]


def test_you_are_shown_the_name_of_a_kept_chat_that_a_paid_run_is_not_told(
    tmp_path: Path,
) -> None:
    log = two_chats()
    kept = [
        replace(event, payload={**event.payload, "private": True})
        if event.type == RUN_STARTED and event.session_id == "sess-a"
        else event
        for event in log.events
    ]
    look = tool(tmp_path, ReadOnlyLog(kept))
    found = asked(look, count="work_time", by="chat")
    assert "Tea list" not in found.text and "Other chats: 4.0 s" in found.text
    assert found.left_out == (LeftOut("chat", "sess-a", "Tea list"),)
    about = asked(look, count="work_time", by="chat", only={"about": "tea"})
    assert "Nothing fits." in about.text and about.left_out == found.left_out
    # A total names no chat, so none was left out of it.
    assert asked(look, count="work_time", by="total").left_out == ()
    here = asked(
        tool(tmp_path / "here", ReadOnlyLog(kept), "private_run"),
        count="work_time",
        by="chat",
    )
    assert "Tea list [sess-a]: 4.0 s" in here.text and here.left_out == ()


def test_a_title_somebody_else_wrote_marks_the_answer(tmp_path: Path) -> None:
    # A forwarded message gives a chat with no name its title.
    look = tool(tmp_path, ReadOnlyLog(two_chats(outside=True).events))
    assert not asked(look, count="work_time", by="chat").clean
    assert asked(look, count="work_time", by="total").clean


def test_what_cannot_be_asked_is_said_and_nothing_is_counted(tmp_path: Path) -> None:
    broken = ReadOnlyLog(
        (), Failure("unavailable", "none", "The disk is gone.", "test")
    )
    found = asked(tool(tmp_path, broken), count="chats", by="tool")
    assert found.is_error and found.clean and found.use is None


def test_a_log_that_does_not_read_is_a_failure_in_plain_words(tmp_path: Path) -> None:
    broken = ReadOnlyLog(
        (), Failure("unavailable", "none", "The disk is gone.", "test")
    )
    look = tool(tmp_path, broken)
    arguments: dict[str, JsonValue] = {"count": "money", "by": "total"}
    assert asyncio.run(look.call(LOOK_AT_USE, arguments)) == UNCOUNTED


def test_it_only_reads(tmp_path: Path) -> None:
    look = tool(tmp_path, ReadOnlyLog(()))
    (entry,) = look.list_tools()
    assert (entry.action_class, entry.outward, entry.seen_by_others) == (
        "read",
        False,
        False,
    )
    # A target is shown in the chat, where `money by chat` would be a raw name.
    assert look.target(LOOK_AT_USE, {"count": "money", "by": "chat"}) == "."
    for refused in (
        asyncio.run(look.plan(LOOK_AT_USE, {})),
        asyncio.run(look.apply(LOOK_AT_USE, {}, Plan("x", None, None))),
    ):
        assert isinstance(refused, ToolResult) and refused.is_error
    assert asyncio.run(look.check({})) is None
