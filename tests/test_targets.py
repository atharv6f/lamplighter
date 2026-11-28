"""The target of each built-in tool from its arguments, and the targets of its plans."""

import asyncio
import random
from pathlib import Path

import pytest

from lamplighter.adapters.builtin_tools import BuiltinTools
from lamplighter.adapters.builtin_tools.work_paths import path_target
from lamplighter.ports import JsonObject, Plan
from tests.builtin_kit import tools_on

# The parts a made-up path is built from: plain names, names that only look
# like a step up or a step in place, the steps themselves, and an empty one.
PARTS = ("a", "b", "Tea.txt", "é", ".git", "..", ".", "", "...", ".a", "a b")
# A step up is rarer than the rest, so many paths stay in the work folder.
WEIGHTS = (4, 4, 4, 2, 1, 1, 1, 1, 1, 1, 1)
PATHS = 400
PATH_TOOLS = ("read_file", "search_files", "write_file", "edit_file")


def made_up_paths(seed: int) -> list[str]:
    generator = random.Random(seed)
    paths: list[str] = []
    for _ in range(PATHS):
        parts = generator.choices(PARTS, WEIGHTS, k=generator.randint(1, 5))
        path = "/".join(parts)
        paths.append(("/" + path) if generator.random() < 0.2 else path)
    return paths


@pytest.fixture
def work(tmp_path: Path) -> Path:
    work = tmp_path / "work"
    work.mkdir()
    return work.resolve()


def test_a_path_in_the_work_folder_gives_the_path_below_it() -> None:
    root = "/Users/you/lamplighter-work"
    assert path_target("notes/todo.md", root) == "notes/todo.md"
    assert path_target("./notes//todo.md", root) == "notes/todo.md"
    assert path_target("notes/../todo.md", root) == "todo.md"
    assert path_target(f"{root}/todo.md", root) == "todo.md"
    assert path_target(".", root) == "."
    assert path_target("", root) == "."
    assert path_target(root, root) == "."


def test_a_path_out_of_the_work_folder_gives_where_it_leads() -> None:
    root = "/Users/you/lamplighter-work"
    assert (
        path_target("../Documents/Lamplighter/bench/tasks/a/check.sh", root)
        == "/Users/you/Documents/Lamplighter/bench/tasks/a/check.sh"
    )
    assert path_target("/etc/hosts", root) == "/etc/hosts"
    assert path_target("/", root) == "/"
    assert path_target("../../../..", root) == "/"
    # A name that only starts like the work folder is not in it.
    assert (
        path_target("../lamplighter-work2/a", root) == "/Users/you/lamplighter-work2/a"
    )


def test_each_tool_takes_its_target_from_its_own_argument(work: Path) -> None:
    tools = tools_on(work)
    assert tools.target("read_file", {"path": "a/b.txt"}) == "a/b.txt"
    assert tools.target("write_file", {"path": "a/b.txt", "content": ""}) == "a/b.txt"
    assert tools.target("edit_file", {"path": "../x"}) == f"{work.parent}/x"
    assert tools.target("search_files", {"pattern": "tea", "path": "a"}) == "a"
    assert tools.target("search_files", {"pattern": "tea"}) == "."
    assert tools.target("read_output", {"id": "out-1"}) == "out-1"
    assert (
        tools.target("web_fetch", {"url": "https://example.com/../a"})
        == "https://example.com/../a"
    )
    assert tools.target("load_skill", {"name": "brew"}) == "brew"
    assert tools.target("shell", {"command": "rm -rf /"}) == "."


@pytest.mark.parametrize(
    "name", [*PATH_TOOLS, "read_output", "web_fetch", "load_skill"]
)
def test_an_argument_that_is_not_a_text_gives_the_work_folder(
    work: Path, name: str
) -> None:
    tools = tools_on(work)
    for value in (7, None, ["a"], {"path": "a"}, True):
        arguments: JsonObject = {
            "path": value,
            "id": value,
            "url": value,
            "name": value,
        }
        assert tools.target(name, arguments) == "."


def test_every_made_up_path_gives_the_text_rule_for_every_path_tool(work: Path) -> None:
    tools = tools_on(work)
    for path in made_up_paths(seed=1):
        expected = path_target(path, str(work))
        for name in PATH_TOOLS:
            assert tools.target(name, {"path": path}) == expected, (name, path)
        assert expected in (".", "/") or not expected.endswith("/"), path


def test_every_plan_has_the_target_its_call_gives(work: Path) -> None:
    tools = tools_on(work)
    planned = 0
    for path in made_up_paths(seed=2):
        write: JsonObject = {"path": path, "content": "green\n"}
        plan = asyncio.run(tools.plan("write_file", write))
        if not isinstance(plan, Plan):
            continue
        planned += 1
        assert plan.target == tools.target("write_file", write), path
        asyncio.run(tools.apply("write_file", write, plan))
        edit: JsonObject = {"path": path, "old_text": "green", "new_text": "mint"}
        edited = asyncio.run(tools.plan("edit_file", edit))
        assert isinstance(edited, Plan), (path, edited)
        assert edited.target == tools.target("edit_file", edit), path
    # Enough of the made-up paths land in the work folder to mean something.
    assert planned >= PATHS // 8


def test_a_plan_with_a_part_that_steps_out_and_back_has_the_same_target(
    work: Path,
) -> None:
    tools: BuiltinTools = tools_on(work)
    arguments: JsonObject = {"path": f"../{work.name}/a/./b.txt", "content": "x"}
    plan = asyncio.run(tools.plan("write_file", arguments))
    assert isinstance(plan, Plan), plan
    assert plan.target == "a/b.txt" == tools.target("write_file", arguments)
