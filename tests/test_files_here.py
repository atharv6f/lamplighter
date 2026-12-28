"""What a run is told of the files a model on this Mac wrote, and what it notes.

The built-in tools do the work. The executor takes the closed files away for as
long as a command runs, since the real wall needs a Mac; `test_wall.py` tests it.
"""

import asyncio
import contextlib
import dataclasses
import os
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import pytest

from lamplighter.adapters.sqlite import SqliteFilesKeptHere
from lamplighter.adapters.system_clock import SystemClock
from lamplighter.core import closed_files, files_here, run_turn
from lamplighter.core.files_here import CANT_RUN, NAME_TAKEN, FilesReader, WithFilesHere
from lamplighter.core.run_spec import RunSpec
from lamplighter.ports import (
    CLOSED_PATHS,
    Command,
    ExecResult,
    Failure,
    FilesKeptHere,
    JsonObject,
    Plan,
    ToolProvider,
    ToolResult,
)
from tests.builtin_kit import settings_for, tools_on
from tests.direct_executor import DirectExecutor
from tests.fake_clock import FakeClock
from tests.loop_kit import in_memory
from tests.model_by_request import ModelByRequest
from tests.run_history import SESSION, SPEC, call, inbound
from tests.sqlite.helpers import opened
from tests.test_run_rules import DONE, calls

SECRET = "marzipan"


class ClosingExecutor(DirectExecutor):
    """Runs each command with its closed paths moved out of its reach."""

    async def run(self, command: Command) -> ExecResult | Failure:
        beside = self._work.parent
        away = [
            (Path(path), beside / f"away-{number}")
            for number, path in enumerate(command.closed)
        ]
        for path, aside in away:
            path.rename(aside)
        try:
            return await super().run(dataclasses.replace(command, closed=()))
        finally:
            for path, aside in away:
                aside.rename(path)


@dataclass
class World:
    """A work folder, the list, and what a run in each kind of chat has."""

    work: Path
    files: FilesKeptHere

    def chat(self, session: str, kept: bool, *typed: str) -> WithFilesHere:
        tools = tools_on(self.work, executor=ClosingExecutor(self.work, SystemClock()))
        return WithFilesHere(tools, self.files, FilesReader(session, kept, typed))

    def here(self, name: str, **arguments: str) -> ToolResult:
        """What a chat kept on this Mac does."""
        return done(self.chat("sess-kept", True), name, **arguments)

    def paid(self, name: str, *typed: str, **arguments: str) -> ToolResult:
        """What a chat on another model gets, after you typed this to it."""
        return done(self.chat("sess-paid", False, *typed), name, **arguments)


@pytest.fixture
def world(tmp_path: Path) -> Iterator[World]:
    work = tmp_path.resolve() / "work"
    work.mkdir()
    scratch = Path(settings_for(work).scratch_dir)
    for folder in ("home", "tmp"):
        (scratch / folder).mkdir(parents=True)
    connection = opened(tmp_path / "state.db")
    files = SqliteFilesKeptHere(
        connection, FakeClock(), os.getpid(), str(work), str(scratch)
    )
    yield World(work, files)
    connection.close()


def done(tools: WithFilesHere, name: str, **arguments: str) -> ToolResult:
    """Run a read, or plan and apply a change."""
    given: JsonObject = dict(arguments)

    async def scene() -> object:
        if name in ("read_file", "search_files", "read_only_shell"):
            return await tools.call(name, given)
        plan = await tools.plan(name, given)
        return await tools.apply(name, given, plan) if isinstance(plan, Plan) else plan

    got = asyncio.run(scene())
    assert isinstance(got, ToolResult), got
    return got


def test_a_run_s_file_tools_go_by_its_model_and_your_words(world: World) -> None:
    world.here("write_file", path="notes.md", content=f"My {SECRET}.")
    reads = calls(call("call_a", "read_file", path="notes.md"))

    def told(spec: RunSpec, text: str) -> str:
        model = ModelByRequest(
            lambda request: DONE if len(request.messages) > 1 else reads
        )
        # The tools read in a thread, which a made-up clock would not wait for.
        loop = in_memory(model, SystemClock(), tools=tools_on(world.work))
        deps = dataclasses.replace(loop.deps, files_here=world.files)

        async def scene() -> None:
            await loop.inbox.accept(inbound("m-1", text))
            await run_turn(SESSION, spec, deps)

        asyncio.run(scene())
        assert len(model.requests) == 2
        return str(model.requests[-1].messages)

    assert SECRET not in told(SPEC, "What is in my notes?")
    assert SECRET in told(SPEC, "What is in notes.md?")
    # A model wrote what a helper is asked, so nothing in it is your word.
    helper = dataclasses.replace(SPEC, depth=1)
    assert SECRET not in told(helper, "What is in notes.md?")


def left(result: ToolResult) -> list[str]:
    assert all(each.kind == "file" for each in result.left_out)
    return [each.title for each in result.left_out]


def test_a_file_a_kept_chat_wrote_is_not_there_for_a_paid_one(world: World) -> None:
    world.here("write_file", path="notes.md", content=f"My {SECRET}.")
    (world.work / "yours.md").write_text(f"Yours, on {SECRET}.")
    read = world.paid("read_file", path="notes.md")
    never = world.paid("read_file", path="never.md")
    assert read.is_error and left(read) == ["notes.md"] and left(never) == []
    assert read.text.replace("notes.md", "never.md") == never.text
    edited = world.paid("edit_file", path="notes.md", old_text="My", new_text="A")
    missed = world.paid("edit_file", path="never.md", old_text="My", new_text="A")
    assert edited.is_error and edited.text.replace("notes", "never") == missed.text
    found = world.paid("search_files", pattern=SECRET)
    assert "yours.md" in found.text and "notes.md" not in found.text
    assert left(found) == ["notes.md"]
    assert "notes.md" not in world.paid("search_files", pattern="My ").text
    at_it = world.paid("search_files", pattern=SECRET, path="notes.md")
    assert at_it.is_error and "Yours" not in at_it.text and left(at_it) == ["notes.md"]
    # A chat on this Mac reads it as any file.
    assert SECRET in world.here("read_file", path="notes.md").text


def test_a_paid_chat_s_commands_can_t_open_what_a_kept_command_wrote(
    world: World,
) -> None:
    world.here("shell", command=f"mkdir -p shop && echo {SECRET} > shop/list.txt")
    for name in ("shell", "read_only_shell"):
        got = world.paid(name, command="cat shop/list.txt; cat shop/*")
        assert SECRET not in got.text and left(got) == ["shop/list.txt"]
        # A command that has nothing to do with it says nothing of it.
        assert left(world.paid(name, command="echo hello")) == []
    assert SECRET in world.here("read_only_shell", command="cat shop/list.txt").text


@pytest.mark.parametrize("typed", ["Sum up shop/list.txt", "list.txt", "use shop/"])
def test_you_let_a_chat_use_a_file_by_naming_it(world: World, typed: str) -> None:
    world.here("shell", command=f"mkdir -p shop && echo {SECRET} > shop/list.txt")
    read = world.paid("read_file", typed, path="shop/list.txt")
    assert SECRET in read.text and left(read) == []
    assert SECRET in world.paid("shell", typed, command="cat shop/list.txt").text
    assert SECRET in world.paid("search_files", typed, pattern=SECRET).text
    # It stays kept from any chat you did not name it in.
    assert SECRET not in world.paid("read_file", path="shop/list.txt").text


def test_a_chat_you_sent_out_keeps_the_files_it_wrote(world: World) -> None:
    world.here("write_file", path="notes.md", content=SECRET)
    same = done(world.chat("sess-kept", False), "read_file", path="notes.md")
    assert SECRET in same.text


def test_a_paid_chat_can_t_write_over_a_kept_file(world: World) -> None:
    world.here("write_file", path="notes.md", content=SECRET)
    taken = world.paid("write_file", path="notes.md", content="Mine.")
    assert taken.text == NAME_TAKEN and left(taken) == ["notes.md"]
    assert (world.work / "notes.md").read_text() == SECRET


def test_a_change_planned_before_the_file_was_kept_is_not_made(world: World) -> None:
    tools = world.chat("sess-paid", False)
    given: JsonObject = {"path": "notes.md", "content": "Mine."}
    plan = asyncio.run(tools.plan("write_file", given))
    assert isinstance(plan, Plan)
    world.here("write_file", path="notes.md", content=SECRET)
    late = asyncio.run(tools.apply("write_file", given, plan))
    assert isinstance(late, ToolResult) and late.text == NAME_TAKEN


@pytest.mark.parametrize("way", ["write_file", "shell"])
def test_a_new_file_at_the_name_of_a_deleted_one_is_not_kept(
    world: World, way: str
) -> None:
    world.here("write_file", path="notes.md", content=SECRET)
    world.here("shell", command="rm notes.md")
    if way == "shell":
        world.paid("shell", command="echo Mine. > notes.md")
    else:
        world.paid("write_file", path="notes.md", content="Mine.")
    assert "Mine." in world.paid("read_file", path="notes.md").text


def test_a_write_that_did_not_happen_keeps_no_file(world: World) -> None:
    (world.work / "yours.md").write_text("Yours.")
    plan = asyncio.run(
        world.chat("sess-kept", True).plan(
            "edit_file", {"path": "yours.md", "old_text": "Yours", "new_text": "Mine"}
        )
    )
    assert isinstance(plan, Plan)
    (world.work / "yours.md").write_text("Yours, changed since.")
    again: JsonObject = {"path": "yours.md", "old_text": "Yours", "new_text": "Mine"}
    got = asyncio.run(world.chat("sess-kept", True).apply("edit_file", again, plan))
    assert isinstance(got, ToolResult) and got.effect == "none", got
    assert "Yours" in world.paid("read_file", path="yours.md").text


def test_a_write_cut_off_by_a_kill_is_already_kept(world: World) -> None:
    class Killed(BaseException):
        """Stands for the process ending right after the write."""

    tools = tools_on(world.work)

    class KilledAfterWriting:
        """The same tools, with the process ending once a change is made."""

        def __getattr__(self, name: str) -> Any:
            return getattr(tools, name)

        async def apply(self, *given: Any) -> None:
            await tools.apply(*given)
            raise Killed

    cut = WithFilesHere(
        cast(ToolProvider, KilledAfterWriting()),
        world.files,
        FilesReader("sess-kept", True, ()),
    )
    with pytest.raises(Killed):
        done(cut, "write_file", path="notes.md", content=SECRET)
    assert (world.work / "notes.md").read_text() == SECRET
    assert SECRET not in world.paid("read_file", path="notes.md").text


def test_a_cancelled_command_still_has_its_files_kept(world: World) -> None:
    async def scene() -> None:
        tools = world.chat("sess-kept", True)
        given: JsonObject = {"command": f"echo {SECRET} > notes.md; sleep 30"}
        plan = await tools.plan("shell", given)
        assert isinstance(plan, Plan)
        running = asyncio.ensure_future(tools.apply("shell", given, plan))
        while not (world.work / "notes.md").exists():
            await asyncio.sleep(0.01)
        running.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await running

    asyncio.run(scene())
    assert SECRET not in world.paid("read_file", path="notes.md").text
    (world.work / "later.md").write_text("Yours.")
    assert "Yours." in world.paid("read_file", path="later.md").text


def test_a_list_of_paths_the_model_wrote_is_dropped(world: World) -> None:
    (world.work / "yours.md").write_text("Yours.")
    given: JsonObject = {"command": "cat yours.md", CLOSED_PATHS: ["/anything"]}
    got = asyncio.run(world.chat("sess-paid", False).call("read_only_shell", given))
    assert isinstance(got, ToolResult) and "Yours." in got.text


def test_too_many_files_to_close_stop_a_command_and_say_so_to_you(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    for module in (closed_files, files_here):
        monkeypatch.setattr(module, "MOST_CLOSED", 2)
    world.here("shell", command="for n in 1 2 3; do echo x > $n.txt; done")
    for name, given in (
        ("shell", {"command": "cat *.txt"}),
        ("search_files", {"pattern": "x"}),
    ):
        got = world.paid(name, **given)
        assert got.is_error and got.text == CANT_RUN
        assert left(got) == ["1.txt", "2.txt", "3.txt"]


@pytest.mark.parametrize(
    ("target", "output", "code", "says"),
    [
        # As grep and find on a Mac say it of a path the wall closes.
        ("content", "grep: ./notes.md: Operation not permitted\n", 2, "No matches."),
        (
            "content",
            "grep: ./shop: Operation not permitted\n./a.md\x001:marzipan\n",
            2,
            "1 matching lines in 1 files.\na.md:1: marzipan",
        ),
        ("names", "./notes.md\n./shop/list.md\n", 0, "No files match."),
        (
            "names",
            "find: ./shop: Operation not permitted\n./a.md\n",
            1,
            "1 files.\na.md",
        ),
        # What is not about a closed path is told as ever.
        ("content", "grep: ./notes.md.bak: Input/output error\n", 2, "notes.md.bak"),
    ],
)
def test_a_search_says_nothing_of_what_it_could_not_open(
    world: World, target: str, output: str, code: int, says: str
) -> None:
    class Answers(DirectExecutor):
        async def run(self, command: Command) -> ExecResult | Failure:
            assert command.closed == closed
            return ExecResult(code, None, output.encode(), False, False, False)

    closed = tuple(str(world.work / name) for name in ("notes.md", "shop"))
    tools = tools_on(world.work, executor=Answers(world.work, SystemClock()))
    given: JsonObject = {
        "pattern": SECRET if target == "content" else "*",
        "target": target,
        CLOSED_PATHS: list(closed),
    }
    got = asyncio.run(tools.call("search_files", given))
    assert isinstance(got, ToolResult) and says in got.text, got
    for name in ("shop", "notes.md:"):
        assert name not in got.text
