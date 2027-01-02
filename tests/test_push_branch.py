"""push_branch on a real stage: one commit on the base, to the copy's branch alone."""

import asyncio
import subprocess
import sys
from pathlib import Path

import pytest

from lamplighter.adapters import FakeWallProcesses, SystemClock
from lamplighter.adapters.coding_tools import (
    PUSH_BRANCH,
    CodingTools,
    Pushing,
    PushPlace,
)
from lamplighter.adapters.coding_tools.push_branch import (
    MADE_ANOTHER,
    NO_CHANGE,
    NOT_ON_REMOTE,
    NOT_PUSHABLE,
    NOTHING_SAVED,
    PUSHED,
)
from lamplighter.adapters.git_remote import GitRemote, script_helper
from lamplighter.adapters.git_workspace import GitRepo, GitWorkspace
from lamplighter.adapters.in_memory import (
    InMemoryRepoRemote,
    InMemoryTestRunner,
    InMemoryWorkspace,
    MadeUpRepo,
    MadeUpStage,
)
from lamplighter.ports import (
    CopyWall,
    Executor,
    Failure,
    JsonObject,
    Plan,
    TestReport,
    ToolResult,
    WorkspaceHandle,
)
from tests.contract.made_up_git import GIT, MADE_UP, UV
from tests.contract.workspaces import made_up_source
from tests.direct_executor import DirectExecutor
from tests.github_sign_in import no_fetch, signed_in
from tests.workspace_kit import CODE_RULES, NOW, REPOS, SHOP_MAIN, code_request

ONE = "w" + "1" * 16
# Made up: the remote is a folder, and the shown URL reaches nothing.
SHOWN = "https://github.com/example/shop.git"
AUTHOR = "A Made-up Coder <coder@example.com>"
TOKEN = "made-up-token"
PUSH: JsonObject = {"message": "Round the total\n\nTo the cent."}


def git(folder: Path, *args: str) -> str:
    """Run git in `folder` and give what it printed, with no end of line."""
    ran = subprocess.run(
        [GIT, *args], cwd=folder, env=MADE_UP, capture_output=True, check=True
    )
    return ran.stdout.decode().strip()


class Shop:
    """Your shop's source, its remote, and a copy of it with push_branch."""

    def __init__(self, root: Path) -> None:
        self.source = root / "sources" / "shop"
        made_up_source(self.source, MadeUpRepo({"main": SHOP_MAIN}))
        self.origin = root / "remote.git"
        git(root, "clone", "-q", "--bare", str(self.source), str(self.origin))
        self.code = root / "code"
        settings = {"shop": GitRepo("shop", str(self.source), "main", CODE_RULES)}
        self.workspace = GitWorkspace(
            str(self.code), settings, GIT, UV, MADE_UP["PATH"], _walls,
            FakeWallProcesses(), no_fetch,
        )  # fmt: skip
        self.remote = GitRemote(
            str(self.code),
            {"shop": self.origin.as_uri()},
            GIT,
            MADE_UP["PATH"],
            script_helper(sys.executable),
            signed_in(TOKEN),
        )

    def copy(self) -> tuple[WorkspaceHandle, CodingTools]:
        """Make the copy, and its tools with push_branch."""
        handle = asyncio.run(self.workspace.create(ONE, code_request(), NOW))
        assert isinstance(handle, WorkspaceHandle), handle
        place = PushPlace("shop", SHOWN, ONE, handle.base, AUTHOR)
        pushing = Pushing(self.workspace, self.remote, CODE_RULES, "shop", (place,))
        runner = InMemoryTestRunner(lambda _: TestReport("exited", 0, "", None, 1))
        tools = CodingTools(self.workspace, runner, ONE, CODE_RULES, 30_000, pushing)
        return handle, tools

    def save(self) -> None:
        """Save the copy, as the harness does right before the call."""
        saved = asyncio.run(self.workspace.diff(ONE, NOW))
        assert not isinstance(saved, Failure), saved

    def branches(self) -> dict[str, str]:
        """Give the remote's branches and their tips."""
        listed = git(self.origin, "for-each-ref", "--format=%(refname) %(objectname)")
        return dict(line.split(" ") for line in listed.splitlines())


def _walls(wall: CopyWall) -> Executor:
    return DirectExecutor(Path(wall.work), SystemClock())


def changed(handle: WorkspaceHandle) -> None:
    """Change the copy as an agent would."""
    Path(handle.folder, "shop", "prices.py").write_text(
        "def total(items):\n    return round(sum(items), 2)\n"
    )


def planned(tools: CodingTools) -> Plan | ToolResult | Failure:
    return asyncio.run(tools.plan(PUSH_BRANCH, PUSH))


def pushed(tools: CodingTools) -> tuple[Plan, ToolResult | Failure]:
    plan = planned(tools)
    assert isinstance(plan, Plan), plan
    return plan, asyncio.run(tools.apply(PUSH_BRANCH, PUSH, plan))


def refusal(outcome: object) -> str:
    assert isinstance(outcome, ToolResult), outcome
    assert outcome.is_error and outcome.effect == "none"
    return outcome.text


def test_a_push_is_one_commit_on_the_base_on_the_copy_s_branch_alone(
    tmp_path: Path,
) -> None:
    shop = Shop(tmp_path)
    handle, tools = shop.copy()
    changed(handle)
    shop.save()
    before = shop.branches()
    plan, result = pushed(tools)
    assert plan.target == f"{SHOWN} lamplighter/{ONE}"
    commit = plan.probe["commit"] if plan.probe else None
    assert isinstance(commit, str)
    assert isinstance(result, ToolResult) and result.effect == "done"
    branch = f"lamplighter/{ONE}"
    assert result.text == PUSHED.format(commit=commit, branch=branch, remote=SHOWN)
    assert shop.branches() == {**before, f"refs/heads/{branch}": commit}
    # One commit, on the base, with your author and the message.
    shown = "%P%n%an <%ae>%n%cn <%ce>%n%B"
    assert git(shop.origin, "show", "-s", f"--format={shown}", commit).splitlines() == [
        handle.base,
        AUTHOR,
        AUTHOR,
        "Round the total",
        "",
        "To the cent.",
    ]
    files = git(shop.origin, "diff", "--name-only", handle.base, commit)
    assert files == "shop/prices.py"
    assert asyncio.run(tools.check(plan.probe or {})) is True


def test_a_base_with_a_commit_the_remote_lacks_is_refused_and_pushes_nothing(
    tmp_path: Path,
) -> None:
    shop = Shop(tmp_path)
    # A commit of yours you never pushed, which another remote of your
    # source holds: still not the remote's.
    (shop.source / "NOTES.md").write_text("Private notes.\n")
    git(shop.source, "add", "NOTES.md")
    # The subject holds an escape, which the refusal must not pass on.
    git(shop.source, "commit", "-q", "-m", "Keep my\x1b[2J notes")
    git(shop.source, "update-ref", "refs/remotes/mirror/main", "HEAD")
    handle, tools = shop.copy()
    changed(handle)
    shop.save()
    before = shop.branches()
    text = refusal(planned(tools))
    author = git(shop.source, "log", "-1", "--format=%an")
    subject = "Keep my?[2J notes"
    assert text == NOT_ON_REMOTE.format(count=1, subject=subject, author=author)
    assert shop.branches() == before


def test_a_push_retried_after_its_commit_was_made_pushes_the_same_commit(
    tmp_path: Path,
) -> None:
    shop = Shop(tmp_path)
    handle, tools = shop.copy()
    changed(handle)
    shop.save()
    plan = planned(tools)
    assert isinstance(plan, Plan) and plan.probe is not None
    # As a kill between the commit's ref and the push leaves the stage.
    snapshot = str(plan.probe["snapshot"])
    made = asyncio.run(
        shop.remote.commit_for_push("shop", ONE, snapshot, str(PUSH["message"]), AUTHOR)
    )
    assert made == plan.probe["commit"]
    result = asyncio.run(tools.apply(PUSH_BRANCH, PUSH, plan))
    assert isinstance(result, ToolResult) and result.effect == "done"
    assert shop.branches()[f"refs/heads/lamplighter/{ONE}"] == made


def test_a_copy_never_saved_has_nothing_to_push(tmp_path: Path) -> None:
    _, tools = Shop(tmp_path).copy()
    assert refusal(planned(tools)) == NOTHING_SAVED


def test_a_save_with_no_change_has_nothing_to_push(tmp_path: Path) -> None:
    shop = Shop(tmp_path)
    _, tools = shop.copy()
    shop.save()
    assert refusal(planned(tools)) == NO_CHANGE


def test_a_change_the_tests_rules_refuse_is_not_pushed(tmp_path: Path) -> None:
    shop = Shop(tmp_path)
    handle, tools = shop.copy()
    Path(handle.folder, "tests", "test_prices.py").write_text("")
    shop.save()
    text = refusal(planned(tools))
    assert text.startswith(NOT_PUSHABLE.format(reason=""))
    assert "tests/test_prices.py is protected and was changed." in text


@pytest.mark.parametrize(
    "arguments",
    [
        {},
        {"message": ""},
        {"message": 7},
        {"message": "x" * 2_001},
        {**PUSH, "to": "x"},
    ],
)
def test_a_push_with_no_good_message_is_refused(
    tmp_path: Path, arguments: JsonObject
) -> None:
    shop = Shop(tmp_path)
    handle, tools = shop.copy()
    changed(handle)
    shop.save()
    refusal(asyncio.run(tools.plan(PUSH_BRANCH, arguments)))


class OtherCommit(InMemoryRepoRemote):
    """A remote whose commit for a push is not the one it said it would make."""

    async def commit_for_push(
        self, repo: str, workspace_id: str, snapshot: str, message: str, author: str
    ) -> str | Failure:
        return "f" * 40


def test_a_commit_other_than_the_planned_one_is_never_pushed(tmp_path: Path) -> None:
    stage = MadeUpStage()
    workspace = InMemoryWorkspace(tmp_path, REPOS, {"shop": CODE_RULES}, stage)
    handle = asyncio.run(workspace.create(ONE, code_request(), NOW))
    assert isinstance(handle, WorkspaceHandle), handle
    changed(handle)
    asyncio.run(workspace.diff(ONE, NOW))
    remote = OtherCommit(REPOS, {"shop": {}}, True, stage)
    place = PushPlace("shop", SHOWN, ONE, handle.base, AUTHOR)
    pushing = Pushing(workspace, remote, CODE_RULES, "shop", (place,))
    runner = InMemoryTestRunner(lambda _: TestReport("exited", 0, "", None, 1))
    tools = CodingTools(workspace, runner, ONE, CODE_RULES, 30_000, pushing)
    plan, result = pushed(tools)
    assert refusal(result) == MADE_ANOTHER
    assert asyncio.run(tools.check(plan.probe or {})) is False


def test_a_check_is_true_only_when_the_branch_is_at_the_planned_commit(
    tmp_path: Path,
) -> None:
    shop = Shop(tmp_path)
    handle, tools = shop.copy()
    changed(handle)
    shop.save()
    pushed(tools)
    # The branch is there, at the first push's commit, not at this one's.
    again: JsonObject = {"message": "Round the total, said again"}
    plan = asyncio.run(tools.plan(PUSH_BRANCH, again))
    assert isinstance(plan, Plan) and plan.probe is not None
    assert asyncio.run(tools.check(plan.probe)) is False
    asyncio.run(tools.apply(PUSH_BRANCH, again, plan))
    assert asyncio.run(tools.check(plan.probe)) is True
