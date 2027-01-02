"""A review's start: the pull request fetched, its copy made, and its first row put."""

import asyncio
import dataclasses
from pathlib import Path

import pytest

from lamplighter.adapters.in_memory import (
    InMemoryInbox,
    InMemoryRepoRemote,
    InMemoryTestRunner,
    InMemoryWorkspace,
    MadeUpPull,
    MadeUpRepo,
    MadeUpStage,
)
from lamplighter.core.review_start import (
    CUT_NOTE,
    FORK_NOT_RUN,
    MOST_TEXT_CHARS,
    MOVED,
    NO_COMMAND,
    NO_GITHUB,
    ReviewStartParts,
    prepare_review,
)
from lamplighter.core.session_copy import PrepareReview
from lamplighter.ports import (
    Failure,
    Inbound,
    InboxEntry,
    PullAsk,
    PullHeads,
    Sender,
    TestReport,
    WorkspaceAsk,
    review_rules,
)
from tests.contract.remotes import FORK, OWN
from tests.workspace_kit import (
    CODE_RULES,
    NOW,
    SHOP,
    SHOP_FORK,
    SHOP_MAIN,
    run,
)

ONE = "w" + "1" * 16
PASSED = TestReport("exited", 0, "1 passed in 0.10s", None, 100)
FAILED = TestReport("exited", 1, "1 failed in 0.10s", None, 100)
HIDDEN = 50
LONG = 60
BINARY = 61
UNSEEN = 62
# Branches a pull request can bring, besides the made-up shop's own.
BRANCHES = {
    "fork-7": SHOP_FORK,
    "hidden": {**SHOP_MAIN, "shop/note.py": "X = 1​\n".encode()},
    "long": {**SHOP_MAIN, "shop/long.py": b"A = 1\n" * 12_000},
    "binary": {**SHOP_MAIN, "shop/logo.png": b"\x89PNG\0\0\1"},
    "unseen": {**SHOP_MAIN, "shop/blank.py": ("\u200b" * 20_000).encode()},
}


class Kit:
    """A fake remote and workspace sharing a stage, a runner, and an inbox."""

    def __init__(self, tmp_path: Path, report: TestReport = PASSED) -> None:
        repos = {"shop": MadeUpRepo({**SHOP.branches, **BRANCHES})}
        self.pulls: dict[int, MadeUpPull] = {
            OWN: MadeUpPull("discount", own=True),
            FORK: MadeUpPull("fork-7", own=False),
            HIDDEN: MadeUpPull("hidden", own=True),
            LONG: MadeUpPull("long", own=True),
            BINARY: MadeUpPull("binary", own=True),
            UNSEEN: MadeUpPull("unseen", own=True),
        }
        stage = MadeUpStage()
        self.remote = InMemoryRepoRemote(repos, {"shop": self.pulls}, stage=stage)
        self.workspace = InMemoryWorkspace(tmp_path, repos, {"shop": CODE_RULES}, stage)
        self.runner = InMemoryTestRunner(lambda _: report)
        self.inbox = InMemoryInbox(1_000_000)
        self.rules = CODE_RULES
        self.github: dict[str, str] = {"shop": "made-up-owner/shop"}

    def prepare(self, pull: int = OWN, kept_here: bool = False) -> Failure | None:
        """Put your review's first row for `pull`, then start the review."""
        row = first_row(pull, kept_here)
        accepted = run(self.inbox.accept(row))
        assert not isinstance(accepted, Failure), accepted
        (entry,) = [r for r in self.pending() if r.inbound.native_id == "n1"]
        assert entry.inbound.workspace is not None
        parts = ReviewStartParts(self.remote, self.runner, self.github)
        return run(
            prepare_review(
                PrepareReview(entry),
                self.workspace,
                parts,
                {"shop": self.rules},
                self.inbox,
                NOW,
            )
        )

    def heads(self, pull: int) -> PullHeads:
        """Fetch `pull` for another workspace, to know its commits."""
        heads = run(self.remote.fetch_pull("shop", pull, "main", "w" + "9" * 16))
        assert isinstance(heads, PullHeads), heads
        return heads

    def pending(self) -> tuple[InboxEntry, ...]:
        rows = run(self.inbox.pending())
        assert not isinstance(rows, Failure), rows
        return rows

    def prepared(self) -> Inbound:
        """Give the row the review's start put."""
        (row,) = [r.inbound for r in self.pending() if r.inbound.native_id != "n1"]
        return row


def first_row(pull: int, kept_here: bool) -> Inbound:
    """Your review's first row, as the command puts it."""
    return Inbound(
        channel="telegram",
        native_id="n1",
        conversation="sess-a",
        sender=Sender("owner", True),
        kind="message",
        text=f"[Review pull request #{pull} of shop.]",
        sent_at=NOW,
        received_at=NOW,
        kept_here=kept_here,
        workspace=WorkspaceAsk(ONE, None, PullAsk("shop", pull, "main")),
    )


def test_a_review_of_your_branch_puts_a_row_with_its_change_and_tests(
    tmp_path: Path,
) -> None:
    kit = Kit(tmp_path)
    assert kit.prepare() is None
    row = kit.prepared()
    heads = kit.heads(OWN)
    head, main = heads.head, heads.merge_base
    # Your session's channel and conversation, and the harness's words.
    assert (row.channel, row.native_id, row.conversation) == (
        "telegram",
        "n1#prepared",
        "sess-a",
    )
    assert (row.sender, row.outside, row.kept_here) == (
        Sender("harness", True),
        True,
        False,
    )
    assert row.workspace is not None and row.workspace.request is not None
    request = row.workspace.request
    assert (request.mode, request.pull, request.head_is_own) == ("review", OWN, True)
    assert (request.head, request.base) == (head, main)
    assert row.workspace.review == PullAsk("shop", OWN, "main")
    assert row.text.startswith(
        f"[Pull request #{OWN} of shop, head {head[:12]}, parted from main at"
        f" {main[:12]}. Written by someone else.]\n\nTests: pass."
    )
    assert "The change: 1 files, +" in row.text
    assert "shop/discount.py" in row.text
    # The tests ran once, on the saved head, under review rules.
    (job,) = kit.runner.jobs
    assert job.rules == review_rules(CODE_RULES)
    assert job.changed == ("shop/discount.py",)


def test_a_failed_test_run_gives_its_outcome_and_first_line(tmp_path: Path) -> None:
    kit = Kit(tmp_path, FAILED)
    assert kit.prepare() is None
    tests_line = kit.prepared().text.split("\n\n")[1]
    assert tests_line.startswith("Tests: fail. ")
    assert len(tests_line) > len("Tests: fail. ")


def test_a_fork_s_branch_is_reviewed_with_no_tests_run(tmp_path: Path) -> None:
    kit = Kit(tmp_path)
    assert kit.prepare(FORK) is None
    row = kit.prepared()
    assert row.text.split("\n\n")[1] == FORK_NOT_RUN
    assert row.workspace is not None and row.workspace.request is not None
    assert row.workspace.request.head_is_own is False
    assert kit.runner.jobs == []


def test_a_repository_whose_tests_nobody_named_is_reviewed_without_them(
    tmp_path: Path,
) -> None:
    kit = Kit(tmp_path)
    kit.rules = dataclasses.replace(CODE_RULES, command=())
    assert kit.prepare() is None
    assert kit.prepared().text.split("\n\n")[1] == NO_COMMAND
    assert kit.runner.jobs == []


def test_a_kept_review_asks_for_a_kept_copy(tmp_path: Path) -> None:
    kit = Kit(tmp_path)
    assert kit.prepare(kept_here=True) is None
    row = kit.prepared()
    assert row.kept_here is True
    assert row.workspace is not None and row.workspace.request is not None
    assert row.workspace.request.kept_here is True


def test_a_pull_request_that_moved_after_a_kill_is_started_again(
    tmp_path: Path,
) -> None:
    kit = Kit(tmp_path)
    assert kit.prepare() is None
    # A kill before the row was saved: the next try finds the copy, and
    # the pull request has moved on since.
    kit.inbox = InMemoryInbox(1_000_000)
    kit.pulls[OWN] = MadeUpPull("fixtures", own=True)
    found = kit.prepare()
    assert isinstance(found, Failure)
    assert (found.kind, found.message) == ("conflict", MOVED)
    assert [r.inbound.native_id for r in kit.pending()] == ["n1"]


def test_a_fetch_that_fails_is_given_and_puts_nothing(tmp_path: Path) -> None:
    kit = Kit(tmp_path)
    found = kit.prepare(pull=99)
    assert isinstance(found, Failure) and found.kind == "invalid_input"
    assert [r.inbound.native_id for r in kit.pending()] == ["n1"]
    assert run(kit.workspace.workspaces()) == ()


def test_a_repository_with_no_github_name_is_refused_before_its_copy(
    tmp_path: Path,
) -> None:
    kit = Kit(tmp_path)
    kit.github = {}
    found = kit.prepare()
    assert isinstance(found, Failure)
    assert (found.kind, found.message) == (
        "invalid_input",
        NO_GITHUB.format(repo="shop"),
    )
    assert [r.inbound.native_id for r in kit.pending()] == ["n1"]
    assert run(kit.workspace.workspaces()) == ()
    assert kit.runner.jobs == []


def test_a_hidden_character_in_the_change_is_shown_as_its_code(
    tmp_path: Path,
) -> None:
    kit = Kit(tmp_path)
    assert kit.prepare(HIDDEN) is None
    text = kit.prepared().text
    assert "X = 1⟨U+200B⟩" in text
    assert "​" not in text


def test_a_long_diff_is_cut_and_says_so(tmp_path: Path) -> None:
    kit = Kit(tmp_path)
    assert kit.prepare(LONG) is None
    text = kit.prepared().text
    assert text.endswith(f"\n{CUT_NOTE}")
    assert len(text) == MOST_TEXT_CHARS + 1 + len(CUT_NOTE)
    # The pull request's header and tests come first, so they are kept.
    assert text.startswith(f"[Pull request #{LONG} of shop")


def test_a_diff_of_hidden_characters_is_cut_once_they_are_shown(
    tmp_path: Path,
) -> None:
    kit = Kit(tmp_path)
    assert kit.prepare(UNSEEN) is None
    text = kit.prepared().text
    # Each of the 20,000 hidden characters shows as 8: cut after that.
    assert len(text) == MOST_TEXT_CHARS + 1 + len(CUT_NOTE)
    assert "⟨U+200B⟩" in text


def test_a_binary_file_is_named_with_its_size(tmp_path: Path) -> None:
    kit = Kit(tmp_path)
    assert kit.prepare(BINARY) is None
    assert "Binary: shop/logo.png, 7 bytes." in kit.prepared().text


def test_tests_stopped_by_a_cancel_let_the_cancel_go_on(tmp_path: Path) -> None:
    kit = Kit(tmp_path, TestReport("stopped", None, "", None, 0))
    with pytest.raises(asyncio.CancelledError):
        kit.prepare()
    assert [r.inbound.native_id for r in kit.pending()] == ["n1"]
