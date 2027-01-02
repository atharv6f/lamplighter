"""Main builds coding sessions' parts from `[code]`, or says why there are none."""

import asyncio
import contextlib
import dataclasses
import os
import shutil
import socket
import stat
import threading
from collections.abc import Callable
from pathlib import Path

import httpx
import pytest

from lamplighter.adapters import (
    FakeExecutor,
    FakeSecrets,
    FakeWallProcesses,
    FakeWebSearch,
    SystemClock,
)
from lamplighter.adapters.builtin_tools import WebAccess, write_file
from lamplighter.adapters.builtin_tools.work_paths import WorkFolder
from lamplighter.adapters.in_memory import InMemoryBlobStore, InMemoryRepoHost
from lamplighter.app import main
from lamplighter.app.chat import Tooling
from lamplighter.app.code_settings import CodeRepo, CodeSettings, rules_of_repo
from lamplighter.app.coding_parts import CodingBuild, CopyTooling
from lamplighter.app.config import Config, load_config
from lamplighter.app.connector_approval import copy_path as reviewed_path
from lamplighter.app.connector_file import mapping_path
from lamplighter.app.connector_servers import ReadyServers
from lamplighter.app.github_accounts import GitHubAccounts
from lamplighter.app.job_ticker import code_repos
from lamplighter.app.shared_work_folder import SharedWorkFolder
from lamplighter.core import NO_CODE_SETTINGS, SCREEN_PORTS, NoCoding
from lamplighter.core.accounts import Account, AccountUse
from lamplighter.ports import (
    BlobStore,
    Clock,
    Command,
    ConnectorServer,
    CopyWall,
    Failure,
    HttpServer,
    JsonObject,
    Plan,
    Secret,
    StaticSignIn,
    ToolResult,
    WorkspaceHandle,
)
from tests.closed_at_end import close_at_end
from tests.stub_tools import StubTools
from tests.test_connector_approval import copy_text
from tests.test_connector_file import HTTP_FILE
from tests.tooling_kit import ENDED_WELL, tooling_for, with_tool_folders

SETTINGS = Path(__file__).parents[1] / "lamplighter.toml"


def git_saying(folder: Path, version: str) -> str:
    """A made-up git that only tells its version."""
    program = folder / "bin" / "git"
    program.parent.mkdir(parents=True, exist_ok=True)
    program.write_text(f"#!/bin/sh\necho 'git version {version}'\n")
    program.chmod(stat.S_IRWXU)
    return str(program)


def coded(folder: Path, version: str) -> Config:
    """Settings with a `[code]` table of one repository, run with a made-up git."""
    config = with_tool_folders(load_config(SETTINGS), folder / "store")
    repo = CodeRepo(
        name="shop",
        path=str(folder / "shop"),
        default_branch="main",
        remote=None,
        github=None,
        protected=("tests",),
        runner_files=("conftest.py",),
        test_command=("uv", "run", "--frozen", "python", "-m", "pytest", "-q"),
        test_seconds=600,
        env="none",
        loopback=False,
        record=(),
    )
    code = CodeSettings(
        dir=str(folder / "copies"),
        git=git_saying(folder, version),
        uv="/usr/bin/true",
        author="Lamplighter <lamplighter@localhost.invalid>",
        max_lines=400,
        max_files=20,
        repos=(repo,),
    )
    return dataclasses.replace(config, code=code)


def built_from(config: Config) -> CodingBuild | NoCoding:
    """Main's coding parts, with connectors of the process as the service has."""
    secrets = FakeSecrets({})
    connectors = main.ProcessConnectors(secrets, lambda secret: None)
    return main.coding_build(config, SystemClock(), connectors)


def made_in(
    build: Callable[[Config, BlobStore, WorkspaceHandle], CopyTooling | Failure],
    config: Config,
    blobs: BlobStore,
    handle: WorkspaceHandle,
) -> CopyTooling:
    """The tools `build` makes in a copy whose folder is there, closed at the end."""
    made = build(config, blobs, handle)
    assert not isinstance(made, Failure), made
    close_at_end(made.close)
    return made


def handle_in(folder: Path) -> WorkspaceHandle:
    """A made-up copy, its folders made, with one file in it."""
    copy, scratch = folder / "copy", folder / "copy-scratch"
    copy.mkdir()
    scratch.mkdir()
    (copy / "note.txt").write_text("Made-up note in the copy.\n")
    return WorkspaceHandle(
        workspace_id="w" + "3" * 16,
        repo="shop",
        folder=str(copy),
        scratch=str(scratch),
        branch="lamplighter/w" + "3" * 16,
        base="a" * 40,
        head="a" * 40,
        mode="code",
        pull=None,
        tainted=False,
        kept_here=False,
        head_is_own=True,
        frozen=(),
    )


def test_with_no_code_table_there_are_no_coding_sessions(tmp_path: Path) -> None:
    config = dataclasses.replace(coded(tmp_path, "2.57.0"), code=None)
    assert built_from(config) == NoCoding(NO_CODE_SETTINGS)


async def asked(built: CodingBuild) -> str | None:
    return await built.git_problem()


def test_the_git_the_settings_name_is_the_one_asked_for_its_version(
    tmp_path: Path,
) -> None:
    old = built_from(coded(tmp_path / "old", "2.51.2"))
    fixed = built_from(coded(tmp_path / "fixed", "2.57.0"))
    assert isinstance(old, CodingBuild)
    assert isinstance(fixed, CodingBuild)
    problem = asyncio.run(asked(old))
    assert problem is not None
    assert "code.git is git 2.51.2, which lacks the fix" in problem
    assert asyncio.run(asked(fixed)) is None


def test_a_git_with_the_fix_builds_each_repository_s_rules(
    tmp_path: Path,
) -> None:
    config = coded(tmp_path, "2.57.0")
    built = built_from(config)
    assert isinstance(built, CodingBuild)
    assert config.code is not None
    (repo,) = config.code.repos
    assert built.rules == {"shop": rules_of_repo(repo, config.code)}
    assert built.rules["shop"].modules == ("pytest",)


def test_a_review_fetches_only_from_a_repository_s_own_remote(tmp_path: Path) -> None:
    built = built_from(coded(tmp_path, "2.57.0"))
    assert isinstance(built, CodingBuild)
    # The made-up shop names no remote, so its pull requests cannot be had.
    fetched = asyncio.run(
        built.review.remote.fetch_pull("shop", 4, "main", "w" + "1" * 16)
    )
    assert isinstance(fetched, Failure) and fetched.kind == "invalid_input"
    assert "remote" in fetched.message


def test_a_review_names_each_repository_s_github_name_that_has_one(
    tmp_path: Path,
) -> None:
    config = coded(tmp_path, "2.57.0")
    assert config.code is not None
    (shop,) = config.code.repos
    named = dataclasses.replace(shop, github="made-up-owner/shop")
    unnamed = dataclasses.replace(shop, name="cart", path=str(tmp_path / "cart"))
    code = dataclasses.replace(config.code, repos=(named, unnamed))
    built = built_from(dataclasses.replace(config, code=code))
    assert isinstance(built, CodingBuild)
    assert built.review.github == {"shop": "made-up-owner/shop"}


def test_a_review_on_telegram_is_made_against_each_repository_s_default_branch(
    tmp_path: Path,
) -> None:
    config = coded(tmp_path, "2.57.0")
    assert config.code is not None
    (shop,) = config.code.repos
    cart = dataclasses.replace(
        shop, name="cart", path=str(tmp_path / "cart"), default_branch="trunk"
    )
    code = dataclasses.replace(config.code, repos=(shop, cart))
    built = built_from(dataclasses.replace(config, code=code))
    assert isinstance(built, CodingBuild)
    assert built.default_branches == {"shop": "main", "cart": "trunk"}


class Lookups:
    """A web whose lookups are noted and never answered."""

    def __init__(self) -> None:
        self.asked: list[str] = []

    def __call__(self) -> WebAccess:
        async def resolve(host: str, port: int) -> tuple[str, ...]:
            del port
            self.asked.append(host)
            raise socket.gaierror(socket.EAI_NONAME, "Made-up: no such name.")

        def transport() -> httpx.AsyncBaseTransport:
            raise AssertionError("no fetch gets past the lookup")

        return WebAccess(resolve=resolve, transport=transport, search=FakeWebSearch())


def fetch(tooling: Tooling) -> None:
    fetched = asyncio.run(
        tooling.tools.call("web_fetch", {"url": "https://made-up.example/"})
    )
    assert isinstance(fetched, ToolResult), fetched
    assert fetched.is_error


def test_a_copy_s_tools_work_in_the_copy_behind_its_own_wall(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lookups = Lookups()
    monkeypatch.setattr(main, "open_web", lookups)
    config = coded(tmp_path, "2.57.0")
    Path(config.tools.work_dir).mkdir()
    built = built_from(config)
    assert isinstance(built, CodingBuild)
    handle = handle_in(tmp_path)
    shown = made_in(built.tooling, config, InMemoryBlobStore(1_000), handle).tooling
    read = asyncio.run(shown.tools.call("read_file", {"path": "note.txt"}))
    assert not isinstance(read, Failure)
    assert "Made-up note in the copy." in read.text
    assert shown.undoer is not None
    entries = asyncio.run(shown.undoer.now())
    assert not isinstance(entries, Failure)
    assert "note.txt" in entries
    # The copy's wall is not the work folder's: it has its own profiles,
    # and it takes a command in the copy and refuses one in the work folder.
    work = SharedWorkFolder(config.tools.work_dir)
    plain = main.builtin_tooling(config, SystemClock(), lookups(), work)
    with contextlib.closing(plain(InMemoryBlobStore(1_000))) as work_tools:
        work_wall = work_tools.executor.wall()
    assert shown.executor.wall()["profile_sha256"] != work_wall["profile_sha256"]
    assert OUTSIDE not in ran_in(shown, handle.folder).message
    assert OUTSIDE in ran_in(shown, config.tools.work_dir).message
    fetch(shown)
    assert lookups.asked == ["made-up.example"]


OUTSIDE = "is outside the work folder"


def with_notes(config: Config, folder: Path) -> Config:
    """The settings with a reviewed notes server in your own folder."""
    own = folder / "own"
    mapping_path(str(own), "notes").parent.mkdir(parents=True)
    mapping_path(str(own), "notes").write_text(HTTP_FILE)
    reviewed = reviewed_path(config.store.dir, "notes")
    reviewed.parent.mkdir(parents=True)
    reviewed.write_bytes(copy_text())
    context = dataclasses.replace(config.context, own_dir=str(own))
    return dataclasses.replace(config, context=context)


def test_the_shown_tools_in_a_copy_have_the_process_s_connectors(
    tmp_path: Path,
) -> None:
    config = with_notes(coded(tmp_path, "2.57.0"), tmp_path)
    connectors = main.ProcessConnectors(FakeSecrets({}), lambda secret: None)
    plain = tooling_for(config, StubTools(SystemClock()))(InMemoryBlobStore(10))
    first = connectors.joined(config, InMemoryBlobStore(10), plain)
    built = main.coding_build(config, SystemClock(), connectors)
    assert isinstance(built, CodingBuild)
    handle = handle_in(tmp_path)
    shown = made_in(built.tooling, config, InMemoryBlobStore(1_000), handle).tooling

    # A run in a copy can call each tool its config's spec lists.
    def notes(tooling: Tooling) -> set[str]:
        names = {entry.spec.name for entry in tooling.tools.list_tools()}
        return {name for name in names if name.startswith("notes__")}

    assert notes(shown) == notes(first) != set()
    # The same links as every config's, so one server never runs twice.
    assert shown.connectors.compensator is first.connectors.compensator


def test_only_githubs_own_accounts_reach_a_repository_the_main_one_first() -> None:
    def server(name: str, url: str = main.GITHUB_SERVER) -> ConnectorServer:
        signed = StaticSignIn("static")
        return ConnectorServer(
            name, "github", HttpServer("http", url), signed, 30, (), (), {}, None
        )

    def account(name: str, use: AccountUse = "fits", main: bool = False) -> Account:
        return Account(name, "github", "GitHub", name, use=use, main=main)

    ready = ReadyServers(
        (
            server("github"),
            server("github10"),
            server("github2"),
            server("github3"),
            server("github4", "https://not-github.example/mcp"),
        ),
        (),
        {
            "github": account("github"),
            "github10": account("github10"),
            "github2": account("github2", main=True),
            "github3": account("github3", "private"),
            "github4": account("github4"),
        },
    )
    assert main.github_ids(ready) == ("github2", "github", "github10")


def test_a_copy_s_pushes_sign_in_with_the_account_it_was_fetched_with(
    tmp_path: Path,
) -> None:
    code = coded(tmp_path, "2.57.0").code
    assert code is not None

    async def token(account: str) -> Secret | Failure:
        return Secret("github", f"made-up-token-of-{account}")

    both = GitHubAccounts(
        lambda: ("github", "github2"), lambda _: InMemoryRepoHost(()), token
    )
    remote = main.remote_with(code, both, {"shop": "github2"})
    signs_in = vars(remote)["_token_now"]
    given = [asyncio.run(signs_in(repo)) for repo in ("shop", "garden")]
    assert [secret.reveal() for secret in given] == [
        "made-up-token-of-github2",
        "made-up-token-of-github",
    ]


def ran_in(tooling: Tooling, cwd: str) -> Failure:
    """Run a command in `cwd`, which off macOS the wall never starts."""
    command = Command(("true",), cwd, {}, "read_only", 1_000, 100)
    ran = asyncio.run(tooling.executor.run(command))
    assert isinstance(ran, Failure), ran
    return ran


def test_a_command_s_undo_copies_the_copy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A fake executor in place of the wall, so the command runs off macOS.
    def executor(
        config: Config, clock: Clock, wall: CopyWall, shut: tuple[int, ...] | None
    ) -> FakeExecutor:
        del config, clock, shut
        return FakeExecutor(Path(wall.work), lambda command: ENDED_WELL)

    monkeypatch.setattr(main, "copy_executor", executor)
    config = coded(tmp_path, "2.57.0")
    Path(config.tools.work_dir).mkdir()
    built = built_from(config)
    assert isinstance(built, CodingBuild)
    handle = handle_in(tmp_path)
    tools = made_in(
        built.tooling, config, InMemoryBlobStore(100_000), handle
    ).tooling.tools
    arguments: JsonObject = {"command": "ls"}
    plan = asyncio.run(tools.plan("shell", arguments))
    assert isinstance(plan, Plan), plan
    ran = asyncio.run(tools.apply("shell", arguments, plan))
    assert isinstance(ran, ToolResult), ran
    assert ran.undo is not None
    assert ran.undo["root"] == os.path.realpath(handle.folder)


def open_handles() -> int:
    return len(os.listdir("/dev/fd"))


def test_closing_a_copy_s_tools_closes_every_handle_they_opened(
    tmp_path: Path,
) -> None:
    config = coded(tmp_path, "2.57.0")
    Path(config.tools.work_dir).mkdir()
    built = built_from(config)
    assert isinstance(built, CodingBuild)
    handle = handle_in(tmp_path)
    before = open_handles()
    made = made_in(built.tooling, config, InMemoryBlobStore(1_000), handle)
    # The copies, the tools and the undoer share one handle on the copy.
    assert open_handles() == before + 1
    made.close()
    assert open_handles() == before


def test_a_copy_whose_folder_is_gone_has_no_tools(tmp_path: Path) -> None:
    config = coded(tmp_path, "2.57.0")
    built = built_from(config)
    assert isinstance(built, CodingBuild)
    handle = handle_in(tmp_path)
    shutil.rmtree(handle.folder)
    made = built.tooling(config, InMemoryBlobStore(1_000), handle)
    assert isinstance(made, Failure)
    assert made.kind == "unavailable"
    assert "cannot be opened" in made.message


def test_uv_s_folder_is_on_the_copy_s_path_only_when_a_repository_asks_for_uv(
    tmp_path: Path,
) -> None:
    config = coded(tmp_path, "2.57.0")
    assert config.code is not None
    git_folder = str(Path(config.code.git).parent)
    # Unchecked, a relative uv would put a folder of the copy on the PATH.
    unchecked = dataclasses.replace(config.code, uv="uv")
    assert main.copy_path(unchecked) == f"{git_folder}:/usr/bin:/bin"
    (repo,) = config.code.repos
    asked = dataclasses.replace(
        config.code,
        uv="/opt/made-up/bin/uv",
        repos=(dataclasses.replace(repo, env="uv"),),
    )
    assert main.copy_path(asked) == f"{git_folder}:/opt/made-up/bin:/usr/bin:/bin"


def test_a_copy_s_tools_are_busy_while_a_change_is_written(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    gate = threading.Event()
    job_of = write_file.write_job

    def held_job(
        work: WorkFolder, arguments: JsonObject, probe: JsonObject
    ) -> Callable[[], ToolResult | Failure] | ToolResult:
        job = job_of(work, arguments, probe)
        if isinstance(job, ToolResult):
            return job

        def held() -> ToolResult | Failure:
            gate.wait(5.0)
            return job()

        return held

    monkeypatch.setattr(write_file, "write_job", held_job)
    config = coded(tmp_path, "2.57.0")
    Path(config.tools.work_dir).mkdir()
    built = built_from(config)
    assert isinstance(built, CodingBuild)
    handle = handle_in(tmp_path)
    made = made_in(built.tooling, config, InMemoryBlobStore(100_000), handle)
    tools = made.tooling.tools
    arguments: JsonObject = {"path": "new.txt", "content": "Made-up text.\n"}

    async def scene() -> tuple[bool, bool, bool]:
        plan = await tools.plan("write_file", arguments)
        assert isinstance(plan, Plan), plan
        before = made.busy()
        writing = asyncio.ensure_future(tools.apply("write_file", arguments, plan))
        await asyncio.sleep(0.05)
        during = made.busy()
        # The copy's other tools, made while the write runs, are busy too
        # and guard the file as the tools that started it do.
        other = made_in(built.tooling, config, InMemoryBlobStore(100_000), handle)
        assert other.busy()
        assert await other.tooling.tools.check(plan.probe or {}) is None
        again = await other.tooling.tools.plan("write_file", arguments)
        assert isinstance(again, Plan), again
        refused = await other.tooling.tools.apply("write_file", arguments, again)
        assert isinstance(refused, ToolResult), refused
        assert refused.is_error
        assert "is still being written" in refused.text
        gate.set()
        await writing
        return before, during, made.busy() or other.busy()

    assert asyncio.run(scene()) == (False, True, False)


def test_the_list_command_reads_the_copies_where_the_service_makes_them(
    tmp_path: Path,
) -> None:
    config = coded(tmp_path, "2.47.1")
    assert config.code is not None
    listed = main.listed_workspace(config, config.code, SystemClock())
    built = built_from(config)
    assert isinstance(built, CodingBuild)
    copies = tmp_path / "copies" / "copies" / "w0000000000000001"
    copies.mkdir(parents=True)
    # A copy folder with no record, as a cut-off create leaves, is listed
    # by both.
    found = asyncio.run(listed.workspaces())
    assert not isinstance(found, Failure), found
    assert found == asyncio.run(built.workspace.workspaces())
    assert [(each.workspace_id, each.state) for each in found] == [
        ("w0000000000000001", "unfinished")
    ]


def test_a_copy_s_tools_offer_run_tests_saved_first(
    tmp_path: Path,
) -> None:
    config = coded(tmp_path, "2.57.0")
    tools = dataclasses.replace(config.tools, output_cap_chars=41_000)
    config = dataclasses.replace(config, tools=tools)
    Path(config.tools.work_dir).mkdir()
    built = built_from(config)
    assert isinstance(built, CodingBuild)
    handle = handle_in(tmp_path)
    tooling = made_in(built.tooling, config, InMemoryBlobStore(1_000), handle).tooling
    entries = {entry.spec.name: entry for entry in tooling.tools.list_tools()}
    assert entries["run_tests"].saves_first
    assert entries["run_tests"].output_cap == 41_000
    assert "read_file" in entries
    # The tool judges this copy's saves and none other's.
    target = tooling.tools.target("run_tests", {})
    assert target == f"workspace:{handle.workspace_id}"


def with_remote(config: Config) -> Config:
    """The settings with the shop's remote and an author for its pushes."""
    assert config.code is not None
    (shop,) = config.code.repos
    remote = dataclasses.replace(shop, remote="https://github.com/example/shop.git")
    code = dataclasses.replace(
        config.code, repos=(remote,), author="A Made-up Coder <coder@example.com>"
    )
    return dataclasses.replace(config, code=code)


def listed_names(
    build: Callable[[Config, BlobStore, WorkspaceHandle], CopyTooling | Failure],
    config: Config,
    handle: WorkspaceHandle,
) -> set[str]:
    tooling = made_in(build, config, InMemoryBlobStore(1_000), handle).tooling
    return {entry.spec.name for entry in tooling.tools.list_tools()}


def test_a_copy_of_a_repository_with_a_remote_can_push(
    tmp_path: Path,
) -> None:
    config = with_remote(coded(tmp_path, "2.57.0"))
    Path(config.tools.work_dir).mkdir()
    built = built_from(config)
    assert isinstance(built, CodingBuild)
    handle = handle_in(tmp_path)
    assert "push_branch" in listed_names(built.tooling, config, handle)
    tooling = made_in(built.tooling, config, InMemoryBlobStore(1_000), handle)
    target = tooling.tooling.tools.target("push_branch", {"message": "Tax"})
    assert (
        target
        == f"https://github.com/example/shop.git lamplighter/{handle.workspace_id}"
    )
    # A review only reads, so its copy has no push.
    review = dataclasses.replace(handle, mode="review", pull=4)
    assert "push_branch" not in listed_names(built.tooling, config, review)


def test_a_copy_of_a_repository_with_no_remote_has_no_push(tmp_path: Path) -> None:
    # An author alone, kept for another repository's remote, gives no push.
    config = coded(tmp_path, "2.57.0")
    assert config.code is not None
    code = dataclasses.replace(config.code, author="A Made-up Coder <c@example.com>")
    config = dataclasses.replace(config, code=code)
    Path(config.tools.work_dir).mkdir()
    built = built_from(config)
    assert isinstance(built, CodingBuild)
    handle = handle_in(tmp_path)
    assert "push_branch" not in listed_names(built.tooling, config, handle)


@pytest.mark.parametrize(
    ("head_is_own", "expected"),
    [
        (
            True,
            {
                "load_skill",
                "read_file",
                "read_only_shell",
                "read_output",
                "search_files",
                "web_fetch",
                "web_search",
            },
        ),
        (
            False,
            {
                "load_skill",
                "read_file",
                "read_output",
                "search_files",
                "web_fetch",
                "web_search",
            },
        ),
    ],
    ids=["your branch", "a fork's"],
)
def test_a_review_s_copy_lists_only_its_reads(
    tmp_path: Path, head_is_own: bool, expected: set[str]
) -> None:
    config = coded(tmp_path, "2.57.0")
    Path(config.tools.work_dir).mkdir()
    built = built_from(config)
    assert isinstance(built, CodingBuild)
    handle = dataclasses.replace(
        handle_in(tmp_path), mode="review", pull=4, head_is_own=head_is_own
    )
    tooling = made_in(built.tooling, config, InMemoryBlobStore(1_000), handle).tooling
    assert {entry.spec.name for entry in tooling.tools.list_tools()} == expected
    # A call of a tool that writes is refused, though the copy has one.
    wrote = asyncio.run(
        tooling.tools.plan("write_file", {"path": "note.txt", "content": "x"})
    )
    assert isinstance(wrote, Failure) and "not offered" in wrote.message
    read = asyncio.run(tooling.tools.call("read_file", {"path": "note.txt"}))
    assert not isinstance(read, Failure)
    assert "Made-up note in the copy." in read.text


class NotedEnds(FakeWallProcesses):
    """Notes the marker of each end it is asked for."""

    def __init__(self) -> None:
        super().__init__()
        self.ends: list[str] = []

    async def end(self, marker: str) -> None | Failure:
        self.ends.append(marker)
        return await super().end(marker)


def test_the_build_clears_the_tests_runs_left_in_the_copies_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The processes behind a wall are found only on macOS.
    ends = NotedEnds()

    def noted(clock: Clock) -> NotedEnds:
        del clock
        return ends

    monkeypatch.setattr(main, "SeatbeltWallProcesses", noted)
    config = coded(tmp_path, "2.57.0")
    built = built_from(config)
    assert isinstance(built, CodingBuild) and config.code is not None
    left = Path(config.code.dir) / "checks" / "0123456789abcdef"
    (left / "tree").mkdir(parents=True)

    async def cleared() -> tuple[str, ...]:
        return await built.clear_test_runs()

    assert asyncio.run(cleared()) == ()
    assert not left.exists()
    assert ends.ends == [str(Path(config.code.dir) / "walls" / "0123456789abcdef")]


def test_a_job_may_code_in_each_repository(tmp_path: Path) -> None:
    config = coded(tmp_path, "2.56.1")
    assert code_repos(config) == ("shop",)
    assert code_repos(dataclasses.replace(config, code=None)) is None


# Loopback: a copy's wall, and each wall of its tests, reach this Mac's own
# addresses only when the repository asks, and never on the ports of the
# Mac's own services.

LISTENING = frozenset({5000})
SHUT = tuple(sorted({5000, 6006, 9931, *SCREEN_PORTS}))


class WallsBuilt:
    """Stands in for the copy's executor, and keeps the ports each wall shut."""

    def __init__(self) -> None:
        self.shut: list[tuple[int, ...] | None] = []

    def __call__(
        self, config: Config, clock: Clock, wall: CopyWall, shut: tuple[int, ...] | None
    ) -> FakeExecutor:
        del config, clock
        self.shut.append(shut)
        return FakeExecutor(Path(wall.work), lambda command: ENDED_WELL)


def with_loopback(config: Config, loopback: bool) -> Config:
    assert config.code is not None
    repo = dataclasses.replace(config.code.repos[0], loopback=loopback)
    code = dataclasses.replace(config.code, repos=(repo,))
    return dataclasses.replace(config, code=code)


def walls_of(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    loopback: bool,
    handle: WorkspaceHandle,
) -> list[tuple[int, ...] | None]:
    built_walls = WallsBuilt()
    monkeypatch.setattr(main, "copy_executor", built_walls)
    monkeypatch.setattr(main, "listening_now", lambda: LISTENING)
    config = with_loopback(coded(tmp_path, "2.57.0"), loopback)
    Path(config.tools.work_dir).mkdir()
    built = built_from(config)
    assert isinstance(built, CodingBuild)
    made_in(built.tooling, config, InMemoryBlobStore(1_000), handle)
    return built_walls.shut


@pytest.mark.parametrize(
    ("loopback", "mode", "head_is_own", "shut"),
    [
        (True, "code", True, SHUT),
        (False, "code", True, None),
        (True, "review", True, SHUT),
        (True, "review", False, None),
    ],
    ids=["asked", "not_asked", "own_review", "fork_review"],
)
def test_a_copy_s_wall_has_loopback_only_when_its_repository_asks(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    loopback: bool,
    mode: str,
    head_is_own: bool,
    shut: tuple[int, ...] | None,
) -> None:
    pull = None if mode == "code" else 4
    handle = dataclasses.replace(
        handle_in(tmp_path), mode=mode, pull=pull, head_is_own=head_is_own
    )
    assert walls_of(tmp_path, monkeypatch, loopback, handle) == [shut]


def test_a_tests_wall_has_loopback_only_when_its_rules_ask(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    built_walls = WallsBuilt()
    monkeypatch.setattr(main, "copy_executor", built_walls)
    monkeypatch.setattr(main, "listening_now", lambda: LISTENING)
    walls = main.tests_walls(coded(tmp_path, "2.57.0"), SystemClock())
    wall = CopyWall(str(tmp_path / "tree"), str(tmp_path / "scratch"), (), "marker")
    walls(wall, True)
    walls(wall, False)
    assert built_walls.shut == [SHUT, None]


def test_a_wall_whose_shut_ports_cannot_be_read_has_no_loopback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    built_walls = WallsBuilt()
    monkeypatch.setattr(main, "copy_executor", built_walls)
    monkeypatch.setattr(main, "listening_now", lambda: None)
    walls = main.tests_walls(coded(tmp_path, "2.57.0"), SystemClock())
    walls(CopyWall(str(tmp_path), str(tmp_path), (), "marker"), True)
    assert built_walls.shut == [None]


def test_a_copy_of_a_repository_on_github_pushes_there_and_lists_no_run_tests(
    tmp_path: Path,
) -> None:
    config = coded(tmp_path, "2.57.0")
    Path(config.tools.work_dir).mkdir()
    built = built_from(config)
    assert isinstance(built, CodingBuild)
    handle = dataclasses.replace(handle_in(tmp_path), repo="made-up/garden")
    shown = made_in(built.tooling, config, InMemoryBlobStore(1_000), handle).tooling
    names = {entry.spec.name for entry in shown.tools.list_tools()}
    # No one told the harness how its tests run, so the agent finds out.
    assert "push_branch" in names and "run_tests" not in names
    assert "https://github.com/made-up/garden.git" in shown.tools.target(
        "push_branch", {"message": "Made up"}
    )


def test_a_copy_of_several_pushes_each_to_its_own_place(tmp_path: Path) -> None:
    config = coded(tmp_path, "2.57.0")
    Path(config.tools.work_dir).mkdir()
    built = built_from(config)
    assert isinstance(built, CodingBuild)
    both = "made-up/fence+made-up/garden"
    handle = dataclasses.replace(handle_in(tmp_path), repo=both)
    shown = made_in(built.tooling, config, InMemoryBlobStore(1_000), handle).tooling
    for repo in both.split("+"):
        asked: JsonObject = {"message": "Made up", "repository": repo}
        target = shown.tools.target("push_branch", asked)
        assert target.startswith(f"https://github.com/{repo}.git ")


def test_with_no_github_connection_the_host_and_a_copy_say_so(tmp_path: Path) -> None:
    built = built_from(coded(tmp_path, "2.57.0"))
    assert isinstance(built, CodingBuild)
    listed = asyncio.run(built.host.repos())
    assert isinstance(listed, Failure) and listed.kind == "needs_user"
