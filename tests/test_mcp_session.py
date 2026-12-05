"""The MCP session over stdio, against a made-up server of each revision."""

import asyncio
import json
import os
import subprocess
import sys
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest

from lamplighter.adapters.mcp.server_link import ServerLink
from lamplighter.adapters.mcp_session import McpSession
from lamplighter.adapters.mcp_stdio import StdioTransport
from lamplighter.adapters.mcp_wire import (
    LEGACY,
    MAX_MESSAGE_BYTES,
    META_VERSION,
    MODERN,
    SessionFailure,
)
from tests.fake_clock import FakeClock

SERVER = Path(__file__).with_name("mcp_test_server.py")
# An older legacy version a server may answer the handshake with.
OLDER = "2025-06-18"
NAMES = [f"tool_{place}" for place in range(5)]


class Served:
    """A made-up server started for one test, with the log of what it read."""

    def __init__(self, folder: Path, revision: str, flags: tuple[str, ...]) -> None:
        self.folder = folder
        self.log = folder / "server.log"
        self.argv = [
            sys.executable,
            "-I",
            str(SERVER),
            "--revision",
            revision,
            "--log",
            str(self.log),
            *flags,
        ]
        self.transport: StdioTransport | None = None

    async def session(
        self, probe_seconds: float = 10.0, capabilities: dict[str, Any] | None = None
    ) -> McpSession:
        started = await StdioTransport.start(self.argv, {}, str(self.folder))
        assert isinstance(started, StdioTransport), started
        self.transport = started
        return McpSession(started, "made-up", "0", probe_seconds, capabilities)

    async def opened(
        self, probe_seconds: float = 10.0, capabilities: dict[str, Any] | None = None
    ) -> McpSession:
        made = await self.session(probe_seconds, capabilities)
        assert await made.open() is None
        return made

    def read(self) -> list[dict[str, Any]]:
        lines = self.log.read_text().splitlines() if self.log.exists() else []
        return [json.loads(line) for line in lines]

    def methods(self) -> list[str]:
        return [each["method"] for each in self.read() if "method" in each]

    def starts(self) -> list[dict[str, Any]]:
        return [each for each in self.read() if "started" in each]

    @property
    def dropped(self) -> int:
        assert self.transport is not None
        return self.transport.dropped


def serving(tmp_path: Path, *flags: str, revision: str = "modern") -> Served:
    return Served(tmp_path, revision, flags)


def run[T](scenario: Callable[[], Awaitable[T]]) -> T:
    return asyncio.run(_bounded(scenario))


async def _bounded[T](scenario: Callable[[], Awaitable[T]]) -> T:
    # No test of the session may hang the suite.
    async with asyncio.timeout(30):
        return await scenario()


def text_of(result: dict[str, Any] | SessionFailure) -> str:
    assert isinstance(result, dict), result
    return result["content"][0]["text"]


# Both revisions.


@pytest.mark.parametrize("revision", ["modern", "legacy"])
def test_each_revision_is_found_and_its_tools_listed_and_called(
    tmp_path: Path, revision: str
) -> None:
    served = serving(tmp_path, revision=revision)

    async def scenario() -> None:
        session = await served.opened()
        assert session.revision == (MODERN if revision == "modern" else LEGACY)
        tools = await session.list_tools(5)
        assert isinstance(tools, list)
        assert [tool["name"] for tool in tools] == NAMES
        assert text_of(await session.call_tool("echo", {"x": 1}, 5)) == '{"x": 1}'
        failed = await session.call_tool("fails", {}, 5)
        assert isinstance(failed, dict) and failed["isError"] is True
        unknown = await session.call_tool("no_such_tool", {}, 5)
        assert isinstance(unknown, SessionFailure)
        assert (unknown.kind, unknown.code) == ("protocol_error", -32602)
        assert (
            "Unknown tool" not in unknown.message and "Unknown tool" in unknown.detail
        )
        await session.close()

    run(scenario)
    if revision == "legacy":
        assert served.methods()[:3] == [
            "server/discover",
            "initialize",
            "notifications/initialized",
        ]


def test_a_modern_request_carries_the_version_and_no_capabilities(
    tmp_path: Path,
) -> None:
    served = serving(tmp_path)

    async def scenario() -> None:
        session = await served.opened()
        assert isinstance(await session.call_tool("echo", {}, 5), dict)
        await session.close()

    run(scenario)
    sent = [each for each in served.read() if "method" in each]
    assert "initialize" not in [each["method"] for each in sent]
    for each in sent:
        assert each["params"]["_meta"] == {
            META_VERSION: MODERN,
            "io.modelcontextprotocol/clientCapabilities": {},
        }
    assert [each["id"] for each in sent] == [1, 2]


def test_ids_are_whole_numbers_from_one_never_given_twice(tmp_path: Path) -> None:
    served = serving(tmp_path)

    async def scenario() -> None:
        session = await served.opened()
        await session.list_tools(5)
        await session.call_tool("echo", {}, 5)
        await session.close()

    run(scenario)
    ids = [each["id"] for each in served.read() if "id" in each]
    assert ids == list(range(1, len(ids) + 1))


# Finding the revision.


def test_a_modern_server_with_no_version_in_common_never_falls_back(
    tmp_path: Path,
) -> None:
    served = serving(tmp_path, "--unsupported", "2027-01-01")

    async def scenario() -> SessionFailure | None:
        session = await served.session()
        opened = await session.open()
        assert session.ended
        return opened

    opened = run(scenario)
    assert isinstance(opened, SessionFailure) and opened.kind == "protocol_error"
    assert "2027-01-01" in opened.message
    assert "initialize" not in served.methods()


def test_an_unsupported_version_error_that_names_the_legacy_one_falls_back(
    tmp_path: Path,
) -> None:
    served = serving(
        tmp_path, "--unsupported", f"{LEGACY},2027-01-01", revision="legacy"
    )

    async def scenario() -> str | None:
        session = await served.opened()
        await session.close()
        return session.revision

    assert run(scenario) == LEGACY


@pytest.mark.parametrize("code", [-32020, -32021])
def test_a_modern_refusal_of_the_probe_never_falls_back(
    tmp_path: Path, code: int
) -> None:
    served = serving(tmp_path, "--discover-error", str(code), revision="legacy")

    async def scenario() -> SessionFailure | None:
        session = await served.session()
        return await session.open()

    opened = run(scenario)
    assert isinstance(opened, SessionFailure)
    assert (opened.kind, opened.code) == ("protocol_error", code)
    assert "initialize" not in served.methods()


@pytest.mark.parametrize("code", [-32600, -32602, -32603, -32000])
def test_any_other_error_to_the_probe_falls_back_to_the_legacy_revision(
    tmp_path: Path, code: int
) -> None:
    # The spec's rule is "not a recognized modern answer", never one code.
    served = serving(tmp_path, "--discover-error", str(code), revision="legacy")

    async def scenario() -> str | None:
        session = await served.opened()
        await session.close()
        return session.revision

    assert run(scenario) == LEGACY


def test_an_unsupported_version_error_that_names_the_modern_one_is_modern(
    tmp_path: Path,
) -> None:
    served = serving(tmp_path, "--unsupported", f"2027-01-01,{MODERN}")

    async def scenario() -> str | None:
        session = await served.opened()
        await session.close()
        return session.revision

    assert run(scenario) == MODERN
    assert "initialize" not in served.methods()


def test_a_legacy_server_silent_to_the_probe_is_found_after_the_wait(
    tmp_path: Path,
) -> None:
    served = serving(tmp_path, "--silent-discover", revision="legacy")

    async def scenario() -> str | None:
        session = await served.opened(probe_seconds=0.2)
        await session.close()
        return session.revision

    assert run(scenario) == LEGACY
    cancelled = [
        each
        for each in served.read()
        if each.get("method") == "notifications/cancelled"
    ]
    assert [each["params"]["requestId"] for each in cancelled] == [1]


def test_a_cancel_during_the_legacy_handshake_closes_the_session(
    tmp_path: Path,
) -> None:
    # The legacy revision forbids cancelling `initialize`, so the session
    # ends instead, and no cancel is sent.
    served = serving(tmp_path, "--hang-initialize", revision="legacy")

    async def scenario() -> bool:
        session = await served.session()
        opening = asyncio.ensure_future(session.open())
        while "initialize" not in served.methods():
            await asyncio.sleep(0.02)
        opening.cancel()
        with pytest.raises(asyncio.CancelledError):
            await opening
        return session.ended

    assert run(scenario) is True
    assert "notifications/cancelled" not in served.methods()
    (started,) = served.starts()
    assert not _alive(started["started"])


def test_a_legacy_server_that_offers_the_older_legacy_version_is_spoken_in_it(
    tmp_path: Path,
) -> None:
    served = serving(tmp_path, "--offer-version", OLDER, revision="legacy")

    async def scenario() -> tuple[str | None, str]:
        session = await served.opened()
        tools = await session.list_tools(5)
        assert isinstance(tools, list) and [tool["name"] for tool in tools] == NAMES
        echoed = text_of(await session.call_tool("echo", {"x": 1}, 5))
        await session.close()
        return session.revision, echoed

    assert run(scenario) == (OLDER, '{"x": 1}')
    initialize = next(
        each for each in served.read() if each.get("method") == "initialize"
    )
    # The client asks for its newest legacy version, and goes on in the one given.
    assert initialize["params"]["protocolVersion"] == LEGACY


def test_an_unsupported_version_error_that_names_only_the_older_one_falls_back(
    tmp_path: Path,
) -> None:
    served = serving(
        tmp_path,
        "--unsupported",
        f"{OLDER},2027-01-01",
        "--offer-version",
        OLDER,
        revision="legacy",
    )

    async def scenario() -> str | None:
        session = await served.opened()
        await session.close()
        return session.revision

    assert run(scenario) == OLDER


def test_a_legacy_server_that_offers_another_version_ends_the_session(
    tmp_path: Path,
) -> None:
    served = serving(tmp_path, "--offer-version", "2024-11-05", revision="legacy")

    async def scenario() -> tuple[SessionFailure | None, bool]:
        session = await served.session()
        return await session.open(), session.ended

    opened, ended = run(scenario)
    assert isinstance(opened, SessionFailure) and opened.kind == "protocol_error"
    assert ended


def test_a_legacy_server_s_ping_is_answered_and_its_other_requests_refused(
    tmp_path: Path,
) -> None:
    served = serving(tmp_path, "--ping-first", revision="legacy")

    async def scenario() -> None:
        session = await served.opened()
        assert text_of(await session.call_tool("echo", {}, 5)) == "{}"
        await session.close()

    run(scenario)
    answers = {
        each["id"]: each for each in served.read() if each.get("id") in ("s1", "s2")
    }
    assert answers["s1"]["result"] == {}
    assert answers["s2"]["error"]["code"] == -32601


@pytest.mark.parametrize(
    ("page_size", "pages"), [("2", 100), ("600", 2)], ids=["pages", "tools"]
)
def test_tools_past_the_bounds_are_a_bad_reply(
    tmp_path: Path, page_size: str, pages: int
) -> None:
    served = serving(tmp_path, "--endless-pages", "--page-size", page_size)

    async def scenario() -> list[dict[str, Any]] | SessionFailure:
        session = await served.opened()
        got = await session.list_tools(20)
        await session.close()
        return got

    got = run(scenario)
    assert isinstance(got, SessionFailure) and got.kind == "bad_reply"
    assert served.methods().count("tools/list") == pages


# Replies that are not what was asked for.


def test_a_reply_to_an_id_nobody_waits_for_is_dropped_and_counted(
    tmp_path: Path,
) -> None:
    served = serving(tmp_path, "--wrong-id")

    async def scenario() -> str:
        session = await served.opened()
        got = text_of(await session.call_tool("echo", {"a": 1}, 5))
        await session.close()
        return got

    assert run(scenario) == '{"a": 1}'
    assert served.dropped == 1


def test_a_line_that_is_not_json_is_dropped_and_counted(tmp_path: Path) -> None:
    served = serving(tmp_path, "--garbage-line")

    async def scenario() -> str:
        session = await served.opened()
        got = text_of(await session.call_tool("echo", {}, 5))
        await session.close()
        return got

    assert run(scenario) == "{}"
    assert served.dropped == 1


def test_a_reply_line_of_the_cap_is_read(tmp_path: Path) -> None:
    # A tool's text may be up to 25 MiB, far past a pipe reader's default
    # limit, so the reader must take a line this long.
    served = serving(tmp_path, "--pad-reply-to", str(MAX_MESSAGE_BYTES))

    async def scenario() -> str:
        session = await served.opened()
        got = text_of(await session.call_tool("echo", {"a": 1}, 20))
        await session.close()
        return got

    assert run(scenario) == '{"a": 1}'


def test_a_line_one_byte_past_the_cap_ends_the_session(tmp_path: Path) -> None:
    served = serving(tmp_path, "--pad-reply-to", str(MAX_MESSAGE_BYTES + 1))

    async def scenario() -> tuple[dict[str, Any] | SessionFailure, bool]:
        session = await served.opened()
        got = await session.call_tool("echo", {}, 20)
        ended = session.ended
        await session.close()
        return got, ended

    got, ended = run(scenario)
    assert isinstance(got, SessionFailure) and got.kind == "bad_reply"
    assert ended


def test_a_reply_that_could_not_be_saved_is_dropped_and_the_next_one_read(
    tmp_path: Path,
) -> None:
    served = serving(tmp_path, "--unsavable-reply")

    async def scenario() -> str:
        session = await served.opened()
        got = text_of(await session.call_tool("echo", {}, 5))
        await session.close()
        return got

    assert run(scenario) == "{}"
    assert served.dropped == 1


def test_a_line_nested_too_deep_to_parse_is_dropped_and_counted(
    tmp_path: Path,
) -> None:
    served = serving(tmp_path, "--deep-line")

    async def scenario() -> tuple[str, bool]:
        session = await served.opened()
        got = text_of(await session.call_tool("echo", {}, 5))
        ended = session.ended
        await session.close()
        return got, ended

    assert run(scenario) == ("{}", False)
    assert served.dropped == 1


def test_a_late_reply_to_a_call_given_up_on_does_not_answer_the_next(
    tmp_path: Path,
) -> None:
    served = serving(tmp_path)

    async def scenario() -> tuple[dict[str, Any] | SessionFailure, str]:
        session = await served.opened()
        gave_up = await session.call_tool("late", {}, 0.3)
        nxt = text_of(await session.call_tool("echo", {"next": True}, 5))
        await session.close()
        return gave_up, nxt

    gave_up, nxt = run(scenario)
    assert isinstance(gave_up, SessionFailure) and gave_up.kind == "timed_out"
    assert nxt == '{"next": true}'
    assert served.dropped == 1


# Results that ask for input.


def test_a_result_asking_for_no_input_is_asked_again_with_its_state(
    tmp_path: Path,
) -> None:
    served = serving(tmp_path, "--input-required", "2")

    async def scenario() -> str:
        session = await served.opened()
        got = text_of(await session.call_tool("echo", {"b": 2}, 5))
        await session.close()
        return got

    assert run(scenario) == '{"b": 2}'
    calls = [each for each in served.read() if each.get("method") == "tools/call"]
    assert [each["params"].get("requestState") for each in calls] == [
        None,
        "state-1",
        "state-2",
    ]
    assert len({each["id"] for each in calls}) == 3


def test_a_fourth_result_asking_for_input_is_input_required(tmp_path: Path) -> None:
    served = serving(tmp_path, "--input-required", "4")

    async def scenario() -> dict[str, Any] | SessionFailure:
        session = await served.opened()
        got = await session.call_tool("echo", {}, 5)
        await session.close()
        return got

    got = run(scenario)
    assert isinstance(got, SessionFailure) and got.kind == "input_required"
    assert served.methods().count("tools/call") == 4


def test_a_result_naming_input_it_wants_is_input_required_at_once(
    tmp_path: Path,
) -> None:
    served = serving(tmp_path, "--input-with-requests")

    async def scenario() -> dict[str, Any] | SessionFailure:
        session = await served.opened()
        got = await session.call_tool("echo", {}, 5)
        await session.close()
        return got

    got = run(scenario)
    assert isinstance(got, SessionFailure) and got.kind == "input_required"
    assert served.methods().count("tools/call") == 1


def test_a_result_asking_for_input_with_no_state_is_not_asked_again(
    tmp_path: Path,
) -> None:
    # Nothing would tie a second request to the first, so it could run a
    # change twice.
    served = serving(tmp_path, "--input-without-state")

    async def scenario() -> dict[str, Any] | SessionFailure:
        session = await served.opened()
        got = await session.call_tool("echo", {}, 5)
        await session.close()
        return got

    got = run(scenario)
    assert isinstance(got, SessionFailure) and got.kind == "input_required"
    assert served.methods().count("tools/call") == 1


def test_a_result_of_a_type_this_client_does_not_know_is_a_bad_reply(
    tmp_path: Path,
) -> None:
    served = serving(tmp_path, "--unknown-result-type")

    async def scenario() -> tuple[dict[str, Any] | SessionFailure, bool]:
        session = await served.opened()
        got = await session.call_tool("echo", {}, 5)
        ended = session.ended
        await session.close()
        return got, ended

    got, ended = run(scenario)
    assert isinstance(got, SessionFailure) and got.kind == "bad_reply"
    assert not ended


# Deadlines and cancels.


def test_a_deadline_sends_a_cancel_and_leaves_the_session_open(
    tmp_path: Path,
) -> None:
    served = serving(tmp_path)

    async def scenario() -> tuple[dict[str, Any] | SessionFailure, bool, str]:
        session = await served.opened()
        got = await session.call_tool("slow", {}, 0.3)
        ended = session.ended
        after = text_of(await session.call_tool("echo", {}, 5))
        await session.close()
        return got, ended, after

    got, ended, after = run(scenario)
    assert isinstance(got, SessionFailure) and got.kind == "timed_out"
    assert not ended and after == "{}"
    slow_id = _call_id(served, "slow")
    assert _cancelled(served) == [slow_id]


def test_a_cancelled_task_sends_the_cancel_and_the_cancellation_goes_on(
    tmp_path: Path,
) -> None:
    served = serving(tmp_path)

    async def scenario() -> bool:
        session = await served.opened()
        task = asyncio.ensure_future(session.call_tool("slow", {}, 30))
        while "tools/call" not in served.methods():
            await asyncio.sleep(0.02)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        ended = session.ended
        await session.close()
        return ended

    assert run(scenario) is False
    assert _cancelled(served) == [_call_id(served, "slow")]


def test_a_server_that_stops_reading_times_out_the_write_and_ends(
    tmp_path: Path,
) -> None:
    served = serving(tmp_path, "--stop-reading")

    async def scenario() -> tuple[
        dict[str, Any] | SessionFailure, SessionFailure, float
    ]:
        session = await served.opened()
        first = await session.call_tool("echo", {"big": "x" * (1024 * 1024)}, 0.5)
        began = time.monotonic()
        second = await session.call_tool("echo", {}, 5)
        took = time.monotonic() - began
        assert isinstance(second, SessionFailure)
        await session.close()
        return first, second, took

    first, second, took = run(scenario)
    assert isinstance(first, SessionFailure) and first.kind == "timed_out"
    assert second.kind == "server_ended"
    assert took < 0.5


def test_a_call_cancelled_while_it_waits_to_write_leaves_the_session_open(
    tmp_path: Path,
) -> None:
    # A waits in a write that the stuck server does not read; B waits behind
    # it for the lock. B's deadline cut no line, so only A's ends the
    # session.
    served = serving(tmp_path, "--stop-reading")

    async def scenario() -> tuple[
        SessionFailure, bool, dict[str, Any] | SessionFailure
    ]:
        session = await served.opened()
        big = {"big": "x" * (1024 * 1024)}
        first = asyncio.ensure_future(session.call_tool("echo", big, 2))
        await asyncio.sleep(0.3)
        second = await session.call_tool("echo", {}, 0.3)
        assert isinstance(second, SessionFailure)
        ended_after_second = session.ended
        got_first = await first
        await session.close()
        return second, ended_after_second, got_first

    second, ended_after_second, got_first = run(scenario)
    assert second.kind == "timed_out" and not ended_after_second
    assert isinstance(got_first, SessionFailure) and got_first.kind == "timed_out"


def test_a_program_that_dies_during_a_write_gives_its_status_and_last_words(
    tmp_path: Path,
) -> None:
    served = serving(tmp_path, "--stop-reading", "--exit-while-stuck", "0.5")

    async def scenario() -> dict[str, Any] | SessionFailure:
        session = await served.opened()
        got = await session.call_tool("echo", {"big": "x" * (1024 * 1024)}, 10)
        await session.close()
        return got

    got = run(scenario)
    assert isinstance(got, SessionFailure)
    assert (got.kind, got.exit_status) == ("server_ended", 4)
    assert "made-up last words" in got.detail


# A server that ends.


def test_a_server_that_exits_ends_the_session_with_no_call_and_no_restart(
    tmp_path: Path,
) -> None:
    served = serving(tmp_path, "--exit-after", "1", "--error-words", "made-up words")

    async def scenario() -> tuple[SessionFailure, SessionFailure, float]:
        session = await served.opened()
        assert text_of(await session.call_tool("echo", {}, 5)) == "{}"
        while not session.ended:
            await asyncio.sleep(0.02)
        second = await session.call_tool("echo", {}, 5)
        began = time.monotonic()
        third = await session.call_tool("echo", {}, 5)
        took = time.monotonic() - began
        assert isinstance(second, SessionFailure) and isinstance(third, SessionFailure)
        await session.close()
        return second, third, took

    second, third, took = run(scenario)
    assert (second.kind, second.exit_status) == ("server_ended", 3)
    assert "made-up words" in second.detail
    assert third.kind == "server_ended" and took < 0.1
    assert len(served.starts()) == 1


def test_a_program_that_cannot_start_is_unreachable(tmp_path: Path) -> None:
    async def scenario() -> StdioTransport | SessionFailure:
        return await StdioTransport.start(
            [str(tmp_path / "missing")], {}, str(tmp_path)
        )

    started = run(scenario)
    assert isinstance(started, SessionFailure) and started.kind == "unreachable"


def test_the_child_gets_exactly_the_environment_it_is_given(tmp_path: Path) -> None:
    dumped = tmp_path / "env.json"
    code = "import json,os,sys; open(sys.argv[1],'w').write(json.dumps({**os.environ}))"

    async def scenario() -> None:
        argv = [sys.executable, "-I", "-c", code, str(dumped)]
        started = await StdioTransport.start(argv, {"MADE_UP": "1"}, str(tmp_path))
        assert isinstance(started, StdioTransport)
        while not started.ended:
            await asyncio.sleep(0.02)
        await started.close()

    os.environ["LAMPLIGHTER_MADE_UP_KEY"] = "never-passed-on"
    try:
        run(scenario)
    finally:
        del os.environ["LAMPLIGHTER_MADE_UP_KEY"]
    seen = json.loads(dumped.read_text())
    # Python sets LC_CTYPE itself when it finds no locale, and macOS adds its
    # text encoding; neither came from this process.
    added_by_the_child = {"LC_CTYPE", "__CF_USER_TEXT_ENCODING"}
    assert {name: seen[name] for name in seen if name not in added_by_the_child} == {
        "MADE_UP": "1"
    }


@pytest.mark.parametrize(
    ("flags", "most_seconds"),
    [
        ((), 2.5),
        (("--ignore-stdin-close",), 4.5),
        (("--ignore-stdin-close", "--ignore-term"), 6.5),
        (("--ignore-stdin-close", "--ignore-term", "--grandchild"), 6.5),
        (("--grandchild",), 4.5),
    ],
    ids=[
        "closed input",
        "by SIGTERM",
        "by SIGKILL",
        "with a grandchild",
        "a helper left by a program that ends",
    ],
)
def test_close_ends_the_program_and_its_group(
    tmp_path: Path, flags: tuple[str, ...], most_seconds: float
) -> None:
    served = serving(tmp_path, *flags)

    async def scenario() -> float:
        session = await served.opened()
        began = time.monotonic()
        await session.close()
        took = time.monotonic() - began
        # A second close finds everything ended.
        await session.close()
        return took

    assert run(scenario) < most_seconds
    (started,) = served.starts()
    assert not _alive(started["started"])
    if "grandchild" in started:
        assert not _alive(started["grandchild"])


STUBBORN = ("--ignore-stdin-close", "--ignore-term", "--grandchild")


async def _until_dead(*pids: int) -> bool:
    # A SIGKILL is sent, not waited on, so the test gives it a moment, far
    # less than the 4 seconds a close takes to reach SIGKILL for a program
    # that ignores its input closing and SIGTERM.
    for _ in range(75):
        if not any(_alive(pid) for pid in pids):
            return True
        await asyncio.sleep(0.02)
    return False


def test_kill_now_ends_the_program_and_its_group_at_once(tmp_path: Path) -> None:
    served = serving(tmp_path, *STUBBORN)

    async def scenario() -> bool:
        session = await served.opened()
        (started,) = served.starts()
        assert served.transport is not None
        served.transport.kill_now()
        dead = await _until_dead(started["started"], started["grandchild"])
        await session.close()
        return dead

    assert run(scenario)


def test_a_link_kills_the_program_of_its_open_session(tmp_path: Path) -> None:
    served = serving(tmp_path, *STUBBORN)

    async def started_transport(token: object) -> StdioTransport:
        made = await StdioTransport.start(served.argv, {}, str(tmp_path))
        assert isinstance(made, StdioTransport), made
        return made

    async def scenario() -> bool:
        clock = FakeClock()
        link = ServerLink("notes", {}, started_transport, clock, print, "0", None)
        # Nothing is open yet, so there is nothing to kill.
        link.kill_now()
        assert isinstance(await link.ready(None, 5), McpSession)
        (started,) = served.starts()
        link.kill_now()
        dead = await _until_dead(started["started"], started["grandchild"])
        await link.close()
        return dead

    assert run(scenario)


def test_a_link_kills_a_program_whose_session_is_still_opening(
    tmp_path: Path,
) -> None:
    served = serving(tmp_path, *STUBBORN, "--hang-initialize", revision="legacy")

    async def started_transport(token: object) -> StdioTransport:
        made = await StdioTransport.start(served.argv, {}, str(tmp_path))
        assert isinstance(made, StdioTransport), made
        return made

    async def scenario() -> bool:
        link = ServerLink("notes", {}, started_transport, FakeClock(), print, "0", None)
        opening = asyncio.ensure_future(link.ready(None, 5))
        while not served.starts():
            await asyncio.sleep(0.02)
        (started,) = served.starts()
        # A legacy opening asks `initialize`, which this server never answers.
        await asyncio.sleep(0.2)
        assert not opening.done()
        # The process leaves before the server ever answers its opening.
        link.kill_now()
        dead = await _until_dead(started["started"], started["grandchild"])
        opening.cancel()
        await asyncio.wait([opening])
        return dead

    assert run(scenario)


def _call_id(served: Served, tool: str) -> int:
    (found,) = [
        each["id"]
        for each in served.read()
        if each.get("method") == "tools/call" and each["params"]["name"] == tool
    ]
    return found


def _cancelled(served: Served) -> list[int]:
    return [
        each["params"]["requestId"]
        for each in served.read()
        if each.get("method") == "notifications/cancelled"
    ]


def _alive(pid: int) -> bool:
    # A process killed but not yet reaped by its parent is a zombie, which
    # runs nothing; `ps` names its state Z.
    shown = subprocess.run(
        ["/bin/ps", "-o", "stat=", "-p", str(pid)],
        capture_output=True,
        text=True,
        check=False,
    )
    state = shown.stdout.strip()
    return bool(state) and not state.startswith("Z")
