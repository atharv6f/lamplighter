"""The promises of the tool port, checked on every provider with the same tests."""

import asyncio
import threading
from collections.abc import Callable, Coroutine
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from lamplighter.adapters import (
    MadeUpWorld,
    ScriptedTool,
    ScriptedTools,
    WorldTools,
)
from lamplighter.adapters.browser.provider import BrowserTools
from lamplighter.adapters.coding_tools import CodingTools, Pushing, PushPlace
from lamplighter.adapters.in_memory import (
    InMemoryRepoHost,
    InMemoryRepoRemote,
    InMemoryTestRunner,
    InMemoryWorkspace,
    MadeUpStage,
)
from lamplighter.adapters.repo_listing import LIST_REPOSITORIES, RepoListing
from lamplighter.core.arguments_check import unsupported
from lamplighter.ports import (
    Failure,
    HostedRepo,
    JsonObject,
    Plan,
    ServerQuestion,
    TestReport,
    ToolProvider,
    ToolResult,
    ToolSpec,
)
from tests.builtin_kit import tools_on
from tests.fake_playwright import FakeBrowsers, FakePage
from tests.stub_tools import StubTools
from tests.test_browser_run_lines import SETTINGS
from tests.test_mcp_provider import SLOW_LIMIT, Built, NotesServer
from tests.waiting_clock import WaitingClock, settle
from tests.workspace_kit import CODE_RULES, NOW, REPOS, code_request, run, saved
from tests.workspace_kit import made as made_copy

type Call = tuple[str, JsonObject]


@dataclass
class Made:
    """A provider on a world of its own, and how to look at that world.

    `snapshot` gives what a change would alter. `elsewhere` is a provider of
    the same kind that works in another place. `hold` makes the next apply
    wait until the clock moves on by the change's `hold_s`, for a provider
    whose changes do not wait on the clock by themselves.
    """

    tools: ToolProvider
    snapshot: Callable[[], object]
    clock: WaitingClock
    elsewhere: ToolProvider | None = None
    disturb: Callable[[], None] = lambda: None
    hold: Callable[[], None] = lambda: None


@dataclass(frozen=True)
class Change:
    """A change the suite plans and applies.

    `call` changes the world. `held` is a change whose apply does not end
    until the clock is moved on by `hold_s`. `stubborn` is a change that is
    cancelled while it works, and must still answer truly.
    """

    call: Call
    held: Call
    hold_s: float
    stubborn: Call


@dataclass(frozen=True)
class ToolKind:
    """A provider, and the calls the suite makes on it."""

    make: Callable[[Path, WaitingClock], Made]
    read: Call
    bad: Call
    slow: Call | None = None
    change: Change | None = None
    taints: tuple[str, ...] = field(default=())
    outward: tuple[str, ...] = field(default=())
    outside: tuple[str, ...] = field(default=())
    seen_by_others: tuple[str, ...] = field(default=())
    saves_first: tuple[str, ...] = field(default=())
    beside_others: tuple[str, ...] = field(default=())
    # False for a provider whose changes have no probe, cannot be held by
    # the clock, and give no value when cancelled, as the browser's do.
    probes_and_holds: bool = True


def _echo_spec(name: str) -> ToolSpec:
    schema: JsonObject = {"type": "object", "properties": {"text": {"type": "string"}}}
    return ToolSpec(name=name, description=f"The {name} tool.", arguments_schema=schema)


def _scripted(folder: Path, clock: WaitingClock) -> Made:
    del folder

    async def nap(arguments: JsonObject) -> ToolResult:
        del arguments
        await clock.sleep(60)
        return ToolResult(text="rested", is_error=False, effect="none")

    async def echo(arguments: JsonObject) -> ToolResult:
        text = arguments.get("text")
        if not isinstance(text, str):
            return ToolResult(text="echo needs text.", is_error=True, effect="none")
        return ToolResult(text=text, is_error=False, effect="none")

    tools = ScriptedTools(
        [
            ScriptedTool(_echo_spec("nap"), nap),
            ScriptedTool(_echo_spec("echo"), echo, taints=True, outside=True),
        ]
    )
    return Made(tools, lambda: None, clock)


def _stub(folder: Path, clock: WaitingClock) -> Made:
    del folder
    return Made(StubTools(clock), lambda: None, clock)


def _world(folder: Path, clock: WaitingClock) -> Made:
    del folder
    world = MadeUpWorld(texts={"tea": "green"})
    other = MadeUpWorld(name="world-2", texts={"tea": "green"})

    def snapshot() -> object:
        return (
            dict(world.texts),
            list(world.launched),
            list(world.posted),
            set(world.booked),
        )

    def disturb() -> None:
        world.texts["tea"] = "black, put by hand"

    return Made(
        WorldTools(world, clock),
        snapshot,
        clock,
        elsewhere=WorldTools(other, clock),
        disturb=disturb,
    )


HOLD_S = 5
# Made up: the fake remote reaches nothing.
PUSH_REMOTE = "https://github.com/example/shop.git"
PUSH_AUTHOR = "A Made-up Coder <coder@example.com>"


def _builtin(folder: Path, clock: WaitingClock) -> Made:
    work, other = folder / "work", folder / "other"
    for made in (work, other):
        made.mkdir()
        (made / "tea.txt").write_text("green\n")

    def snapshot() -> object:
        return {
            path.relative_to(work).as_posix(): path.read_bytes()
            for path in sorted(work.rglob("*"))
            if path.is_file()
        }

    def disturb() -> None:
        (work / "tea.txt").write_text("black, put by hand\n")

    kept: list[asyncio.Future[None]] = []

    def hold() -> None:
        # The work of a file tool runs in a worker thread. With the only
        # worker busy until the clock moves on, the apply waits too.
        release = threading.Event()
        pool = ThreadPoolExecutor(max_workers=1)
        asyncio.get_running_loop().set_default_executor(pool)
        # Bounded, so a failing test ends instead of waiting for the worker.
        pool.submit(release.wait, 10)

        async def let_go() -> None:
            await clock.sleep(HOLD_S)
            release.set()

        kept.append(asyncio.ensure_future(let_go()))

    return Made(
        tools_on(work.resolve()),
        snapshot,
        clock,
        elsewhere=tools_on(other.resolve()),
        disturb=disturb,
        hold=hold,
    )


def _coding(folder: Path, clock: WaitingClock) -> Made:
    workspace = InMemoryWorkspace(folder, REPOS, {"shop": CODE_RULES})
    handle = made_copy(run(workspace.create("w1", code_request(), NOW)))
    Path(handle.folder, "shop/prices.py").write_text(
        "def total(items):\n    return 0\n"
    )
    saved(run(workspace.diff("w1", NOW)))
    runner = InMemoryTestRunner(
        lambda job: TestReport("exited", 0, "1 passed", None, 5)
    )
    tools = CodingTools(workspace, runner, "w1", CODE_RULES, 30_000, None)
    return Made(tools, lambda: sorted(handle_files(handle.folder)), clock)


class HeldRemote(InMemoryRepoRemote):
    """The fake remote, keeping each push, whose push can wait on the clock."""

    def __init__(self, clock: WaitingClock, stage: MadeUpStage) -> None:
        super().__init__(REPOS, {"shop": {}}, True, stage)
        self.clock = clock
        self.held = False
        self.pushes: list[tuple[str, str]] = []

    async def push(self, repo: str, commit: str, workspace_id: str) -> str | Failure:
        if self.held:
            await self.clock.sleep(HOLD_S)
        pushed = await super().push(repo, commit, workspace_id)
        if not isinstance(pushed, Failure):
            self.pushes.append((workspace_id, pushed))
        return pushed


def _off_loop[T](work: Coroutine[Any, Any, T]) -> T:
    # Some tests make the provider, or disturb it, while their own loop
    # runs. The fake workspace never waits, so its work runs to its end
    # on a loop of its own, in a thread.
    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, work).result()


def _pushing_copy(
    workspace: InMemoryWorkspace, remote: HeldRemote, workspace_id: str
) -> CodingTools:
    handle = made_copy(_off_loop(workspace.create(workspace_id, code_request(), NOW)))
    Path(handle.folder, "shop/prices.py").write_text(
        "def total(items):\n    return 0\n"
    )
    saved(_off_loop(workspace.diff(workspace_id, NOW)))
    place = PushPlace("shop", PUSH_REMOTE, workspace_id, handle.base, PUSH_AUTHOR)
    pushing = Pushing(workspace, remote, CODE_RULES, "shop", (place,))
    runner = InMemoryTestRunner(
        lambda job: TestReport("exited", 0, "1 passed", None, 5)
    )
    return CodingTools(workspace, runner, workspace_id, CODE_RULES, 30_000, pushing)


def _coding_push(folder: Path, clock: WaitingClock) -> Made:
    stage = MadeUpStage()
    workspace = InMemoryWorkspace(folder, REPOS, {"shop": CODE_RULES}, stage)
    remote = HeldRemote(clock, stage)
    tools = _pushing_copy(workspace, remote, "w1")
    elsewhere = _pushing_copy(workspace, remote, "w2")

    def disturb() -> None:
        # The copy is saved again, with another change.
        copy = folder / "copies" / "w1" / "shop" / "prices.py"
        copy.write_text("def total(items):\n    return 1\n")
        saved(_off_loop(workspace.diff("w1", NOW)))

    def hold() -> None:
        remote.held = True

    return Made(
        tools,
        lambda: list(remote.pushes),
        clock,
        elsewhere=elsewhere,
        disturb=disturb,
        hold=hold,
    )


def handle_files(folder: str) -> list[tuple[str, bytes]]:
    """Give each file under `folder` with its bytes, to see that nothing changed."""
    root = Path(folder)
    return [
        (path.relative_to(root).as_posix(), path.read_bytes())
        for path in root.rglob("*")
        if path.is_file()
    ]


# The browser's presses have no probe, so its changes are held to their
# rules in its own tests, and only its reads here.
BROWSER_TOOLS = (
    "browser_back",
    "browser_find",
    "browser_follow",
    "browser_look",
    "browser_open",
    "browser_press",
    "browser_type",
)
_SHOP = "http://shop.fixture.invalid/"
_SLOW = "http://slow.fixture.invalid/"


_BROWSER_PAGES = {
    _SHOP: FakePage(
        _SHOP, "Made-up shop", '- heading "Made-up" [ref=e2]\n- button "Buy" [ref=e3]'
    ),
    _SLOW: FakePage(_SLOW, "Made-up slow page", "", slow=True),
}
_PRESS: JsonObject = {
    "ref": "e3",
    "element": "Buy",
    "within": "",
    "page": _SHOP,
    "fields": [],
}


def _browser(folder: Path, clock: WaitingClock) -> Made:
    del folder
    browsers = FakeBrowsers(_BROWSER_PAGES)
    tools = BrowserTools(SETTINGS, None, browsers.open, clock)
    # A press needs a page, so the shop is open before the suite's calls.
    # A suite's make may run inside its loop, and the made-up browser never
    # waits, so the open is run to its end in one step, with no loop.
    opening = tools.call("browser_open", {"url": _SHOP})
    with pytest.raises(StopIteration):
        opening.send(None)

    def snapshot() -> object:
        # What the sites would hold of a change: each press and typing. A
        # started browser is not a change to any site.
        return [
            (ref, dict(made.values))
            for made in browsers.started
            for ref in made.pressed
        ] + [made.values for made in browsers.started if made.values]

    def disturb() -> None:
        # The page's script names the button anew, so a press planned for
        # "Buy" no longer matches it.
        browsers.session.current = FakePage(
            _SHOP, "Made-up shop", '- button "Buy now" [ref=e3]'
        )

    elsewhere = FakeBrowsers(_BROWSER_PAGES)
    return Made(
        tools,
        snapshot,
        clock,
        elsewhere=BrowserTools(SETTINGS, None, elsewhere.open, clock),
        disturb=disturb,
    )


def _mcp(folder: Path, clock: WaitingClock) -> Made:
    del folder
    built = Built(NotesServer(), ["made-up-token-1"], clock)
    # The server's notes are made up and never change, so there is nothing
    # to look at. Its changes are not in this suite: its check makes no
    # probes, and its own tests cover each change.
    return Made(built.provider, lambda: None, clock)


def _repo_listing(folder: Path, clock: WaitingClock) -> Made:
    del folder
    host = InMemoryRepoHost((HostedRepo("sam-example/lantern", "main", True),))
    return Made(RepoListing("github", host), lambda: None, clock)


_REPOSITORIES = f"github__{LIST_REPOSITORIES}"
KINDS = {
    "repository list": ToolKind(
        make=_repo_listing,
        read=(_REPOSITORIES, {}),
        bad=(_REPOSITORIES, {"owner": 7}),
        taints=(_REPOSITORIES,),
        outward=(_REPOSITORIES,),
        outside=(_REPOSITORIES,),
    ),
    "scripted": ToolKind(
        make=_scripted,
        read=("echo", {"text": "tea"}),
        bad=("echo", {"text": 7}),
        slow=("nap", {}),
        taints=("echo",),
        outside=("echo",),
    ),
    "stub": ToolKind(
        make=_stub,
        read=("current_time", {}),
        bad=("wait", {"seconds": "soon"}),
        slow=("wait", {"seconds": 600}),
    ),
    "made-up world": ToolKind(
        make=_world,
        read=("note", {"n": 1}),
        bad=("big", {"size": 0}),
        change=Change(
            call=("put", {"name": "tea", "text": "mint"}),
            held=("slow_put", {"name": "tea", "text": "mint"}),
            hold_s=5,
            stubborn=("stubborn_put", {"name": "tea", "text": "mint"}),
        ),
        taints=("page",),
        outward=("post",),
        outside=("page",),
        seen_by_others=("post",),
    ),
    "built-in": ToolKind(
        make=_builtin,
        read=("read_file", {"path": "tea.txt"}),
        bad=("read_file", {"path": 7}),
        taints=(
            "look_at_page",
            "read_file",
            "read_only_shell",
            "read_output",
            "search_files",
            "shell",
            "web_fetch",
            "web_search",
            "zoom_image",
        ),
        outward=("web_fetch", "web_search"),
        outside=("read_output", "web_fetch", "web_search"),
        seen_by_others=("web_fetch", "web_search"),
        beside_others=("web_fetch", "web_search"),
        change=Change(
            call=("write_file", {"path": "tea.txt", "content": "mint\n"}),
            held=("write_file", {"path": "tea.txt", "content": "mint\n"}),
            hold_s=HOLD_S,
            stubborn=(
                "edit_file",
                {"path": "tea.txt", "old_text": "green", "new_text": "mint"},
            ),
        ),
    ),
}
KINDS["browser"] = ToolKind(
    make=_browser,
    read=("browser_open", {"url": _SHOP}),
    bad=("browser_look", {"part": "two"}),
    slow=("browser_open", {"url": _SLOW}),
    change=Change(
        call=("browser_press", _PRESS),
        held=("browser_press", _PRESS),
        hold_s=0,
        stubborn=("browser_press", _PRESS),
    ),
    probes_and_holds=False,
    taints=BROWSER_TOOLS,
    outward=(
        "browser_back",
        "browser_follow",
        "browser_open",
        "browser_press",
        "browser_type",
    ),
    outside=BROWSER_TOOLS,
    seen_by_others=(
        "browser_back",
        "browser_follow",
        "browser_open",
        "browser_press",
        "browser_type",
    ),
)


KINDS["mcp"] = ToolKind(
    make=_mcp,
    read=("notes__list_notes", {"limit": 2}),
    bad=("notes__list_notes", {"limit": "two"}),
    slow=("notes__list_notes", {"limit": SLOW_LIMIT}),
    taints=("notes__add_note", "notes__list_notes"),
    outward=("notes__add_note", "notes__list_notes"),
    outside=("notes__add_note", "notes__list_notes"),
    seen_by_others=("notes__add_note",),
    beside_others=("notes__list_notes",),
)
KINDS["coding"] = ToolKind(
    make=_coding,
    read=("run_tests", {}),
    bad=("run_tests", {"only": "tests/test_prices.py"}),
    saves_first=("run_tests",),
)
PUSH: Call = ("push_branch", {"message": "Round the total"})
KINDS["coding_push"] = ToolKind(
    make=_coding_push,
    read=("run_tests", {}),
    bad=("run_tests", {"only": "tests/test_prices.py"}),
    change=Change(call=PUSH, held=PUSH, hold_s=HOLD_S, stubborn=PUSH),
    outward=("push_branch",),
    seen_by_others=("push_branch",),
    saves_first=("push_branch", "run_tests"),
)
WITH_CHANGES = {name: kind for name, kind in KINDS.items() if kind.change}
WITH_PROBES = {
    name: kind for name, kind in WITH_CHANGES.items() if kind.probes_and_holds
}
SLOW_READS = {name: kind for name, kind in KINDS.items() if kind.slow}


@pytest.fixture(params=list(KINDS.values()), ids=list(KINDS))
def kind(request: pytest.FixtureRequest) -> ToolKind:
    return request.param


@pytest.fixture(params=list(WITH_CHANGES.values()), ids=list(WITH_CHANGES))
def changing(request: pytest.FixtureRequest) -> ToolKind:
    return request.param


@pytest.fixture(params=list(WITH_PROBES.values()), ids=list(WITH_PROBES))
def probing(request: pytest.FixtureRequest) -> ToolKind:
    return request.param


def _change(kind: ToolKind) -> Change:
    assert kind.change is not None
    return kind.change


async def _planned(made: Made, change: Call) -> Plan:
    plan = await made.tools.plan(*change)
    assert isinstance(plan, Plan), plan
    return plan


def test_the_list_is_the_same_twice_and_sorted_by_name(
    kind: ToolKind, tmp_path: Path
) -> None:
    tools = kind.make(tmp_path, WaitingClock()).tools
    first = tools.list_tools()
    assert first == tools.list_tools()
    names = [entry.spec.name for entry in first]
    assert names == sorted(names)
    assert len(set(names)) == len(names)


def test_every_schema_uses_only_what_the_check_knows(
    kind: ToolKind, tmp_path: Path
) -> None:
    tools = kind.make(tmp_path, WaitingClock()).tools
    for entry in tools.list_tools():
        assert unsupported(entry.spec.arguments_schema) == (), entry.spec.name


def test_exactly_the_listed_tools_have_each_flag(
    kind: ToolKind, tmp_path: Path
) -> None:
    entries = kind.make(tmp_path, WaitingClock()).tools.list_tools()
    assert {entry.spec.name for entry in entries if entry.taints} == set(kind.taints)
    assert {entry.spec.name for entry in entries if entry.outward} == set(kind.outward)
    assert {entry.spec.name for entry in entries if entry.outside} == set(kind.outside)
    seen = {entry.spec.name for entry in entries if entry.seen_by_others}
    assert seen == set(kind.seen_by_others)
    saved = {entry.spec.name for entry in entries if entry.saves_first}
    assert saved == set(kind.saves_first)
    beside = {entry.spec.name for entry in entries if entry.beside_others}
    assert beside == set(kind.beside_others)
    # A change always runs alone.
    assert beside <= {e.spec.name for e in entries if e.action_class == "read"}
    # Only what leaves this Mac can be seen by someone else.
    assert seen <= set(kind.outward)


@pytest.mark.parametrize(
    "beside", [k for k in KINDS.values() if k.read[0] in k.beside_others]
)
def test_a_read_that_runs_beside_others_answers_as_it_does_alone(
    beside: ToolKind, tmp_path: Path
) -> None:
    made = beside.make(tmp_path, WaitingClock())
    name, arguments = beside.read

    async def body() -> tuple[object, list[object]]:
        alone = await made.tools.call(name, arguments)
        calls = [made.tools.call(name, arguments) for _ in range(3)]
        return alone, list(await asyncio.gather(*calls))

    alone, together = asyncio.run(body())
    assert isinstance(alone, ToolResult) and not alone.is_error
    assert together == [alone, alone, alone]


def test_a_target_is_the_same_twice_and_leaves_the_world(
    kind: ToolKind, tmp_path: Path
) -> None:
    made = kind.make(tmp_path, WaitingClock())
    before = made.snapshot()
    calls = [kind.read, kind.bad]
    if kind.change is not None:
        calls.append(kind.change.call)
    for name, arguments in calls:
        first = made.tools.target(name, arguments)
        assert first == made.tools.target(name, arguments)
        assert first
    assert made.snapshot() == before


def test_the_target_of_a_plan_is_the_target_of_its_call(
    changing: ToolKind, tmp_path: Path
) -> None:
    made = changing.make(tmp_path, WaitingClock())
    change = _change(changing)
    plan = asyncio.run(_planned(made, change.call))
    assert plan.target == made.tools.target(*change.call)


def test_a_read_run_twice_leaves_the_world_and_gives_the_same_text(
    kind: ToolKind, tmp_path: Path
) -> None:
    made = kind.make(tmp_path, WaitingClock())
    before = made.snapshot()
    first = asyncio.run(made.tools.call(*kind.read))
    second = asyncio.run(made.tools.call(*kind.read))
    assert isinstance(first, ToolResult), first
    assert first == second
    assert not first.is_error
    assert first.effect == "none"
    assert made.snapshot() == before


def test_bad_arguments_give_an_error_result_and_do_not_raise(
    kind: ToolKind, tmp_path: Path
) -> None:
    result = asyncio.run(kind.make(tmp_path, WaitingClock()).tools.call(*kind.bad))
    assert isinstance(result, ToolResult), result
    assert result.is_error
    assert result.effect == "none"


@pytest.mark.parametrize("slow", list(SLOW_READS.values()), ids=list(SLOW_READS))
def test_a_read_can_be_cancelled_while_it_runs(slow: ToolKind, tmp_path: Path) -> None:
    async def scene() -> None:
        made = slow.make(tmp_path, WaitingClock())
        assert slow.slow is not None
        task = asyncio.create_task(made.tools.call(*slow.slow))
        await settle()
        assert not task.done()
        task.cancel()
        await settle()
        assert task.cancelled()

    asyncio.run(scene())


def test_an_unlisted_name_is_a_failure_and_not_a_raise(
    kind: ToolKind, tmp_path: Path
) -> None:
    result = asyncio.run(kind.make(tmp_path, WaitingClock()).tools.call("nothing", {}))
    assert isinstance(result, Failure)
    assert result.kind == "invalid_input"


def test_a_plan_changes_nothing_and_names_the_same_target_twice(
    changing: ToolKind, tmp_path: Path
) -> None:
    made = changing.make(tmp_path, WaitingClock())
    before = made.snapshot()
    first = asyncio.run(_planned(made, _change(changing).call))
    second = asyncio.run(_planned(made, _change(changing).call))
    assert first.target == second.target
    assert made.snapshot() == before


def test_apply_changes_the_world_and_says_done(
    changing: ToolKind, tmp_path: Path
) -> None:
    made = changing.make(tmp_path, WaitingClock())
    before = made.snapshot()
    change = _change(changing).call

    async def scene() -> ToolResult | ServerQuestion | Failure:
        return await made.tools.apply(*change, await _planned(made, change))

    result = asyncio.run(scene())
    assert isinstance(result, ToolResult), result
    assert result.effect == "done"
    assert made.snapshot() != before


def test_apply_after_the_world_changed_refuses_and_changes_nothing(
    changing: ToolKind, tmp_path: Path
) -> None:
    made = changing.make(tmp_path, WaitingClock())
    change = _change(changing).call

    async def scene() -> tuple[ToolResult | ServerQuestion | Failure, object]:
        plan = await _planned(made, change)
        made.disturb()
        disturbed = made.snapshot()
        return await made.tools.apply(*change, plan), disturbed

    result, disturbed = asyncio.run(scene())
    assert isinstance(result, ToolResult), result
    assert result.is_error
    assert result.effect == "none"
    assert made.snapshot() == disturbed


def test_check_says_false_before_the_apply_and_true_after(
    probing: ToolKind, tmp_path: Path
) -> None:
    made = probing.make(tmp_path, WaitingClock())
    change = _change(probing).call

    async def scene() -> tuple[bool | None, bool | None]:
        plan = await _planned(made, change)
        assert plan.probe is not None
        before = await made.tools.check(plan.probe)
        await made.tools.apply(*change, plan)
        return before, await made.tools.check(plan.probe)

    assert asyncio.run(scene()) == (False, True)


def test_check_cannot_tell_for_a_probe_of_an_unknown_kind(
    kind: ToolKind, tmp_path: Path
) -> None:
    tools = kind.make(tmp_path, WaitingClock()).tools
    probe: JsonObject = {"kind": "no_such_probe", "v": 1}
    assert asyncio.run(tools.check(probe)) is None


def test_check_cannot_tell_for_a_probe_made_in_another_place(
    probing: ToolKind, tmp_path: Path
) -> None:
    made = probing.make(tmp_path, WaitingClock())
    assert made.elsewhere is not None
    plan = asyncio.run(_planned(made, _change(probing).call))
    assert plan.probe is not None
    assert asyncio.run(made.elsewhere.check(plan.probe)) is None


def test_apply_of_a_plan_made_in_another_place_refuses_and_changes_nothing(
    changing: ToolKind, tmp_path: Path
) -> None:
    made = changing.make(tmp_path, WaitingClock())
    assert made.elsewhere is not None
    change = _change(changing).call
    before = made.snapshot()
    plan = asyncio.run(_planned(made, change))
    result = asyncio.run(made.elsewhere.apply(*change, plan))
    assert not isinstance(result, ServerQuestion), result
    assert result.effect == "none"
    assert isinstance(result, Failure) or result.is_error
    assert made.snapshot() == before


def test_check_cannot_tell_while_the_apply_of_its_change_is_at_work(
    probing: ToolKind, tmp_path: Path
) -> None:
    change = _change(probing)

    async def scene() -> tuple[bool | None, bool | None]:
        made = probing.make(tmp_path, WaitingClock())
        plan = await _planned(made, change.held)
        assert plan.probe is not None
        made.hold()
        task = asyncio.create_task(made.tools.apply(*change.held, plan))
        await settle()
        assert not task.done()
        during = await made.tools.check(plan.probe)
        await made.clock.advance(change.hold_s)
        await task
        return during, await made.tools.check(plan.probe)

    assert asyncio.run(scene()) == (None, True)


def test_a_cancelled_apply_that_goes_on_still_answers_truly(
    probing: ToolKind, tmp_path: Path
) -> None:
    change = _change(probing)

    async def scene() -> None:
        made = probing.make(tmp_path, WaitingClock())
        before = made.snapshot()
        plan = await _planned(made, change.stubborn)
        made.hold()
        task = asyncio.create_task(made.tools.apply(*change.stubborn, plan))
        await settle()
        task.cancel()
        await made.clock.advance(change.hold_s)
        result = await task
        assert isinstance(result, ToolResult), result
        assert result.effect == "done"
        assert made.snapshot() != before

    asyncio.run(scene())
