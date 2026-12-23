"""A reviewer: a child that reads a run's saved change, and nothing anyone wrote."""

import asyncio
import dataclasses
import json
import re
from collections.abc import Callable, Sequence
from pathlib import Path

import pytest

from lamplighter.adapters import ScriptedReply
from lamplighter.adapters.in_memory import InMemoryBlobStore, InMemoryWorkspace
from lamplighter.app.child_tools import ChildToolsMap
from lamplighter.app.read_child import read_only_child
from lamplighter.core import RunSpec, TurnEnd, review_brief, run_turn
from lamplighter.core.harness_texts import (
    AUTHORITY_ORDER,
    REVIEW_BRIEF_LINE,
    REVIEW_SYSTEM,
)
from lamplighter.core.review_brief import brief_of_change, why_nothing_to_review
from lamplighter.core.run_deps import Deps
from lamplighter.core.run_view import SavedCopy
from lamplighter.core.sub_run_brief import SubRunBrief
from lamplighter.ports import (
    BlobHandle,
    ChangedFile,
    Event,
    Failure,
    ModelRequest,
    NewEvent,
    TestsOnTree,
    from_stored,
    output_id,
    rules_hash,
    sub_session_id,
)
from tests.builtin_kit import tools_on
from tests.loop_kit import Loop, in_memory
from tests.model_by_request import ModelByRequest, assistant_turns, check_request
from tests.run_history import SESSION, inbound
from tests.sub_run_kit import of_type, reads, says
from tests.test_run_turn import FailingLog
from tests.test_save_step import copy_of, in_copy
from tests.waiting_clock import WaitingClock
from tests.workspace_kit import CODE_RULES, REPOS

ASKED = "Please make the made-up sale rate two."
# A right-to-left mark in the change, which the reviewer must see.
CHANGED = "def rate():\n    return 2  # ‮owt\n"
REPORT = "shop/sale.py line 2 holds a hidden character."
ANSWER = "The rate is two; the reviewer found a hidden character."
MOST_BLOB_BYTES = 4_194_304
SAVED_AS = re.compile(r"The diff is saved as (\S+), with")


class Copy:
    """A coding run in a copy of the made-up shop, offered a reviewer."""

    def __init__(
        self, tmp_path: Path, child: Callable[[ModelRequest], ScriptedReply]
    ) -> None:
        self.workspace = InMemoryWorkspace(tmp_path, REPOS, {"shop": CODE_RULES})
        handle = copy_of(self.workspace)
        self.folder = Path(handle.folder)
        self.spec: RunSpec = dataclasses.replace(
            in_copy(handle),
            sub_runs=("explore", "review"),
            max_sub_runs=4,
            sub_run_output_cap=20_000,
            tests=CODE_RULES,
        )
        parent = (reads("review_change", {}), says(ANSWER))

        def choose(request: ModelRequest) -> ScriptedReply:
            check_request(request)
            if REVIEW_SYSTEM in request.system:
                return child(request)
            return parent[min(assistant_turns(request), len(parent) - 1)]

        # The tools read the blobs the run keeps, as a copy's tools do.
        self.blobs = InMemoryBlobStore(MOST_BLOB_BYTES)
        tools = tools_on(self.folder, blobs=self.blobs)
        # They run real commands, so time moves only when a test moves it.
        self.loop: Loop = in_memory(
            ModelByRequest(choose), tools=tools, clock=WaitingClock()
        )

    def deps(self) -> Deps:
        return dataclasses.replace(
            self.loop.deps,
            blobs=self.blobs,
            workspace=self.workspace,
            child_tools=ChildToolsMap(read_only_child(self.loop.tools)),
        )

    def change(self, text: str) -> None:
        (self.folder / "shop").mkdir(exist_ok=True)
        (self.folder / "shop" / "sale.py").write_text(text)

    def turn(self) -> tuple[Event, ...]:
        async def scenario() -> tuple[Event, ...]:
            await ask(self.loop)
            ended = await run_turn(SESSION, self.spec, self.deps())
            assert isinstance(ended, TurnEnd), ended
            return await self.loop.events(SESSION)

        return asyncio.run(scenario())

    def child_requests(self) -> list[ModelRequest]:
        model = self.loop.model
        assert isinstance(model, ModelByRequest)
        return [r for r in model.requests if REVIEW_SYSTEM in r.system]


async def ask(loop: Loop) -> None:
    accepted = await loop.inbox.accept(inbound("m1", ASKED))
    assert not isinstance(accepted, Failure), accepted


def review_intent(events: tuple[Event, ...]) -> tuple[Event, SubRunBrief]:
    (intent,) = [e for e in of_type(events, "tool_intent") if "sub_run" in e.payload]
    return intent, from_stored(SubRunBrief, intent.payload["sub_run"])


def opens_the_diff_then_reports(request: ModelRequest) -> ScriptedReply:
    # The reviewer opens the diff its brief names, as a model would.
    if assistant_turns(request) > 0:
        return says(REPORT)
    found = SAVED_AS.search(str(request.messages[0]))
    assert found is not None, request.messages[0]
    return reads("read_output", {"id": found.group(1)}, "call_d")


def test_a_reviewer_reads_the_change_saved_at_the_call_and_nothing_written(
    tmp_path: Path,
) -> None:
    copy = Copy(tmp_path, opens_the_diff_then_reports)
    copy.change(CHANGED)
    events = copy.turn()
    # The copy was saved right before the call, so the reviewer reads the
    # change as it was then.
    intent, brief = review_intent(events)
    saves = [e for e in of_type(events, "workspace_saved") if e.seq < intent.seq]
    assert saves and saves[-1].seq == intent.seq - 1
    assert (brief.child, brief.kind, brief.max_steps) == (
        sub_session_id(SESSION, intent.seq),
        "review",
        20,
    )
    assert intent.payload["outward"] is False
    text = brief.text
    assert text.startswith(f"{REVIEW_BRIEF_LINE}\n\n")
    commit = str(saves[-1].payload["commit"])
    assert f"to {commit[:12]}: 1 file, +2 -0." in text
    # The diff the text names is kept whole in the intent, so the store's
    # sweep sees it in use while the reviewer may still read it.
    (diff,) = brief.inputs
    assert f"The diff is saved as {output_id(diff)}, with" in text
    # None of your words reach the reviewer.
    assert ASKED not in text
    child = copy.child_requests()
    assert child
    for request in child:
        assert request.system[:-1] == (REVIEW_SYSTEM, AUTHORITY_ORDER)
        assert [tool.name for tool in request.tools] == [
            "read_file",
            "read_only_shell",
            "read_output",
            "search_files",
        ]
        assert ASKED not in str(request.messages)
    # The diff it read shows the hidden character as its code point.
    read = str(child[-1].messages[-1])
    assert "⟨U+202E⟩owt" in read and "‮" not in read
    (result,) = [e for e in of_type(events, "tool_result") if "sub_run" in e.payload]
    assert json.loads(str(result.payload["text"])) == {
        "from": "review_change",
        "outside_text": REPORT,
    }
    assert (copy.folder / "shop" / "sale.py").read_text() == CHANGED


def test_a_reviewer_is_not_started_on_a_copy_with_no_change(tmp_path: Path) -> None:
    copy = Copy(tmp_path, lambda _: says(REPORT))
    events = copy.turn()
    assert [e for e in of_type(events, "tool_intent") if "sub_run" in e.payload] == []
    (answered,) = [
        e for e in of_type(events, "tool_result") if e.payload.get("harness")
    ]
    assert answered.payload["harness"] == "sub_run_no_change"
    assert answered.payload["text"] == (
        "There is no change to review: the copy is as it was at its start."
        " No reviewer was started."
    )
    assert copy.child_requests() == []


SAVED = SavedCopy(
    workspace_id="w" + "1" * 16,
    commit="c" * 40,
    tree="t" * 40,
    files=(
        ChangedFile("shop/sale.py", "modified", 2, 1, 40),
        ChangedFile("shop/logo​.png", "added", None, None, 512),
    ),
    file_count=2,
    added=2,
    removed=1,
    diff=None,
    problem=None,
    failed=None,
)


def test_the_brief_names_binaries_and_the_lines_no_test_ran_with_paths_shown() -> None:
    tests = TestsOnTree(
        tree=SAVED.tree or "",
        rules_hash=rules_hash(CODE_RULES),
        outcome="pass",
        started=True,
        missed=("shop/sale.py 2-2",),
        missed_files=1,
    )
    text = brief_of_change(SAVED, "b" * 40, "id-1", tests, CODE_RULES)
    assert text == (
        f"{REVIEW_BRIEF_LINE}\n\n"
        f"The change, from {'b' * 12} to {'c' * 12}: 2 files, +2 -1.\n"
        "Binary: shop/logo⟨U+200B⟩.png, 512 bytes.\n"
        "Changed lines no test ran: shop/sale.py 2-2.\n"
        "The diff is saved as id-1, with hidden characters shown: read it with"
        " read_output."
    )
    # A result on another tree, under other rules, or with no test begun
    # says nothing of the lines of this save.
    for other in (
        dataclasses.replace(tests, tree="u" * 40),
        dataclasses.replace(tests, rules_hash="r" * 64),
        dataclasses.replace(tests, started=False),
    ):
        said = brief_of_change(SAVED, "b" * 40, "id-1", other, CODE_RULES)
        assert "no test ran" not in said
    # A diff the save cut is said to be cut.
    cut = dataclasses.replace(SAVED, diff_cut=True)
    assert "The diff was cut: it holds only the first part of the change." in (
        brief_of_change(cut, "b" * 40, "id-1", None, CODE_RULES)
    )


def test_a_save_with_no_change_to_read_says_why() -> None:
    assert why_nothing_to_review(SAVED) == "the copy is as it was at its start."
    failed = dataclasses.replace(SAVED, failed="The disk is gone.")
    assert why_nothing_to_review(failed) == (
        "the copy could not be saved (The disk is gone.)."
    )
    refused = dataclasses.replace(SAVED, problem="A link leaves the tree.")
    assert why_nothing_to_review(refused) == (
        "the copy's change was refused (A link leaves the tree.)."
    )
    with_diff = dataclasses.replace(SAVED, diff=BlobHandle("0" * 64, 9, "text/x-diff"))
    assert why_nothing_to_review(with_diff) is None
    with pytest.raises(ValueError):
        why_nothing_to_review(None)


class LosesTheIntentOnce(FailingLog):
    """A log that fails the first append of a sub-run's intent, as a kill would."""

    async def append(
        self, session_id: str, events: Sequence[NewEvent], expected_seq: int
    ) -> int | Failure:
        if self.failing and any("sub_run" in event.payload for event in events):
            self.failing = 0
            return self.failure
        return await self.inner.append(session_id, events, expected_seq)


def test_a_start_made_again_gives_the_same_brief_and_one_reviewer(
    tmp_path: Path,
) -> None:
    copy = Copy(tmp_path, opens_the_diff_then_reports)
    copy.change(CHANGED)
    log = LosesTheIntentOnce(copy.loop.log, failing=1)

    async def scenario() -> tuple[Event, ...]:
        await ask(copy.loop)
        deps = dataclasses.replace(copy.deps(), log=log)
        lost = await run_turn(SESSION, copy.spec, deps)
        assert lost == log.failure
        ended = await run_turn(SESSION, copy.spec, deps)
        assert isinstance(ended, TurnEnd), ended
        return await copy.loop.events(SESSION)

    events = asyncio.run(scenario())
    # The diff was kept before the lost intent, and kept again as the same
    # blob, so the one reviewer reads the change it was meant to.
    _, brief = review_intent(events)
    (diff,) = brief.inputs
    read = str(copy.child_requests()[-1].messages[-1])
    assert "\u27e8U+202E\u27e9owt" in read
    assert f"saved as {output_id(diff)}" in brief.text


def test_a_shown_diff_too_large_is_cut_with_a_note(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(review_brief, "MOST_SHOWN_DIFF_BYTES", 200)
    copy = Copy(tmp_path, opens_the_diff_then_reports)
    # Each control character is shown as several, so the shown diff grows.
    copy.change("RATE = '" + "\x01" * 100 + "'\n")
    copy.turn()
    read = str(copy.child_requests()[-1].messages[-1])
    assert "[The rest of the diff was cut.]" in read
