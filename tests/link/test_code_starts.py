"""You start a coding session, a review, or a session in an old copy, on the link."""

import base64
import dataclasses
from collections.abc import Callable
from pathlib import Path
from typing import cast

import pytest

from lamplighter.adapters.in_memory import InMemoryWorkspace
from lamplighter.app.link import OwnParts
from lamplighter.app.link.code_starts import (
    DISCARDED,
    HELD,
    HOLDERS_UNKNOWN,
    NO_COPY,
    NO_GITHUB,
    NO_PULL,
    NO_REPO,
    NOT_A_BRANCH,
    NOT_PRIVATE,
    NOT_READ,
    PRIVATE,
    REVIEW_TEXT,
    UNFINISHED,
)
from lamplighter.app.link.coding import ACTS
from lamplighter.app.link.images import IMAGE_NOT_HERE, ImageParts, image_add
from lamplighter.app.link.link_coding import Copies, LinkCoding
from lamplighter.app.link.mac_rows import CAP_REACHED, LOCAL_MODEL_DOWN
from lamplighter.core.event_types import MODE_CHANGED
from lamplighter.ports import (
    Failure,
    PullAsk,
    WorkspaceAsk,
    WorkspaceRequest,
    inbound_event_id,
    session_id_for,
    session_workspace_id,
    side_log_id,
)
from lamplighter.ports import owner_records as records
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_link import Refusal
from tests.link.chat_kit import CLIENT, ChatBench, chat_bench, run
from tests.link.copies_kit import FIRST, GIT_GONE, THIRD, failing
from tests.made_up_images import png
from tests.workspace_kit import CODE_RULES, REPOS, code_request

TEXT = "Add a made-up discount."
STARTED = session_id_for("mac", "req-1")
OTHER = "b" * 64


@dataclasses.dataclass
class CodeBench:
    """The chat bench with coding wired: made-up copies, their holders, the repos."""

    chat: ChatBench
    workspace: InMemoryWorkspace
    root: Path
    holders: dict[str, str] | None = dataclasses.field(default_factory=dict[str, str])
    coding_on: bool = True

    def act(self, call: str, params: object) -> object:
        return run(self.chat.runner(ACTS).run(call, params, CLIENT))

    def asks(self) -> list[tuple[str, str, WorkspaceAsk | None, bool]]:
        """Give each waiting row's conversation, text, ask for a copy, and privacy."""
        pending = run(self.chat.inbox.pending())
        assert not isinstance(pending, Failure), pending
        return [
            (
                entry.inbound.conversation,
                entry.inbound.text,
                entry.inbound.workspace,
                entry.inbound.private,
            )
            for entry in pending
        ]

    def make(self, workspace_id: str, private: bool = False) -> None:
        request = dataclasses.replace(code_request(), private=private)
        made = run(self.workspace.create(workspace_id, request, "2026-12-01T09:00:00Z"))
        assert not isinstance(made, Failure), made

    def copies(self) -> Copies | None:
        if not self.coding_on:
            return None
        return Copies(
            self.workspace,
            {"shop": CODE_RULES, "notes": CODE_RULES},
            {"shop": "main", "notes": "trunk"},
            {"shop": "made-up/shop"},
        )


@pytest.fixture
def bench(tmp_path: Path) -> CodeBench:
    chat = chat_bench(tmp_path)
    workspace = InMemoryWorkspace(tmp_path / "copies", REPOS, {"shop": CODE_RULES})
    made = CodeBench(chat, workspace, tmp_path)
    coding = LinkCoding(
        copies=made.copies, holders=lambda: made.holders, settings=lambda: None
    )
    # Coding's parts beside the chat's own, which the new session's plan reads.
    images = chat.context.own.get(ImageParts)
    own = OwnParts([chat.parts, coding, images])
    chat.context = dataclasses.replace(chat.context, own=own)
    return made


def _answer(found: object) -> JsonObject:
    assert isinstance(found, dict), found
    return cast(JsonObject, found)


def _refused(found: object, reason: str, text: str) -> Refusal:
    assert isinstance(found, Refusal), found
    assert (found.reason, found.message.text) == (reason, text), found
    return found


def _start(
    bench: CodeBench,
    repo: str = "shop",
    base: str | None = None,
    private: bool = False,
    mode: records.PermissionMode | None = "ask",
    images: tuple[str, ...] | None = None,
) -> object:
    params = records.CodeStartParams(
        repo=repo,
        base=base,
        private=private,
        text=TEXT,
        mode=mode,
        images=images,
        request_id="req-1",
    )
    return bench.act("code.start", params)


def _review(
    bench: CodeBench, repo: str = "shop", pull: int | None = 7, base: str | None = None
) -> object:
    params = records.CodeReviewParams(
        repo=repo, pull=pull, base=base, request_id="req-1"
    )
    return bench.act("code.review", params)


def _carry_on(
    bench: CodeBench, workspace: str = FIRST, private: bool = False
) -> object:
    params = records.CodeCarryOnParams(
        workspace=workspace, private=private, text=TEXT, request_id="req-1"
    )
    return bench.act("code.carry_on", params)


def _modes_saved(bench: CodeBench) -> list[JsonObject]:
    side = bench.chat.events(side_log_id(STARTED))
    return [event.payload for event in side if event.type == MODE_CHANGED]


# code.start


def test_a_coding_start_saves_its_first_message_asking_for_a_new_copy(
    bench: CodeBench,
) -> None:
    answer = _answer(_start(bench, base="discount", private=True))

    request = WorkspaceRequest(
        repo="shop",
        base="discount",
        head=None,
        mode="code",
        pull=None,
        private=True,
        head_is_own=True,
        job=None,
    )
    ask = WorkspaceAsk(session_workspace_id(STARTED), request)
    assert bench.asks() == [(STARTED, TEXT, ask, True)]
    assert answer["message"] == inbound_event_id("mac", "req-1")
    session = answer["session"]
    assert isinstance(session, dict)
    assert (session["id"], session["session_kind"]) == (STARTED, "coding")
    assert [mode["to"] for mode in _modes_saved(bench)] == ["ask"]


def test_a_coding_start_with_no_mode_takes_your_default(bench: CodeBench) -> None:
    _answer(_start(bench, mode=None))

    assert [mode["to"] for mode in _modes_saved(bench)] == ["auto"]


def test_a_coding_start_carries_the_images_it_names(bench: CodeBench) -> None:
    data = png(280, 140)
    params = records.ImageAddParams(
        upload="up-1",
        size=len(data),
        offset=0,
        base64=base64.b64encode(data).decode("ascii"),
    )
    added = run(image_add(bench.chat.context, params))
    assert isinstance(added, records.ImageAddReturns) and added.image, added

    _answer(_start(bench, images=(added.image.blob.id,)))

    pending = run(bench.chat.inbox.pending())
    assert not isinstance(pending, Failure), pending
    ((image,),) = [entry.inbound.images for entry in pending]
    assert image.handle.sha256 == added.image.blob.id
    assert [ask is not None for _, _, ask, _ in bench.asks()] == [True]


def test_a_coding_start_that_names_no_ready_image_starts_nothing(
    bench: CodeBench,
) -> None:
    _refused(_start(bench, images=("a" * 64,)), "no_such", IMAGE_NOT_HERE)
    assert bench.asks() == []


def test_a_repeat_of_a_coding_start_asks_for_no_second_copy(bench: CodeBench) -> None:
    first = _answer(_start(bench))

    assert _answer(_start(bench)) == first
    assert len(bench.asks()) == 1


def test_a_repository_the_settings_do_not_name_is_refused(bench: CodeBench) -> None:
    _refused(
        _start(bench, repo="garden"), "no_such_repo", NO_REPO.format(repo="garden")
    )
    bench.coding_on = False
    _refused(_start(bench), "no_such_repo", NO_REPO.format(repo="shop"))

    assert bench.asks() == [] and bench.chat.requests() == 0


def test_at_the_cap_the_coding_session_is_saved_and_the_answer_says_so(
    bench: CodeBench,
) -> None:
    bench.chat.day.runs = 10

    refused = _refused(_start(bench), "cap_reached", CAP_REACHED)

    assert refused.effect == "done" and len(bench.asks()) == 1


def test_a_private_coding_start_with_the_local_model_down_is_saved_and_told(
    bench: CodeBench,
) -> None:
    bench.chat.service.local_model_up = False

    _refused(_start(bench, private=True), "local_model_down", LOCAL_MODEL_DOWN)

    assert len(bench.asks()) == 1


def test_in_safe_mode_a_coding_start_is_refused(bench: CodeBench) -> None:
    bench.chat.service.safe = True

    found = _start(bench)

    assert isinstance(found, Refusal) and found.reason == "safe_mode"
    assert bench.asks() == []


# code.review


def test_a_review_asks_for_its_pull_request_against_the_default_branch(
    bench: CodeBench,
) -> None:
    answer = _answer(_review(bench))

    ask = WorkspaceAsk(session_workspace_id(STARTED), None, PullAsk("shop", 7, "main"))
    text = REVIEW_TEXT.format(pull=7, repo="shop")
    assert bench.asks() == [(STARTED, text, ask, False)]
    session = answer["session"]
    assert isinstance(session, dict) and session["session_kind"] == "review"
    assert set(answer) == {"session", "at_pos"}


def test_a_review_against_a_base_you_name_uses_it(bench: CodeBench) -> None:
    _answer(_review(bench, base="release"))

    [(_, _, ask, _)] = bench.asks()
    assert ask is not None and ask.review == PullAsk("shop", 7, "release")


def test_a_review_that_cannot_be_asked_is_refused_with_why(bench: CodeBench) -> None:
    _refused(
        _review(bench, repo="garden"), "no_such_repo", NO_REPO.format(repo="garden")
    )
    _refused(
        _review(bench, repo="notes"), "no_github_name", NO_GITHUB.format(repo="notes")
    )
    _refused(_review(bench, pull=None), "bad_request", NO_PULL)
    said = NOT_A_BRANCH.format(base="a..b")
    _refused(_review(bench, base="a..b"), "bad_request", said)
    bench.coding_on = False
    _refused(_review(bench), "no_such_repo", NO_REPO.format(repo="shop"))

    assert bench.asks() == []


@pytest.mark.parametrize("start", [_start, _review, _carry_on])
def test_each_start_wakes_the_lanes_and_tells_the_watches_a_message_waits(
    bench: CodeBench, start: Callable[[CodeBench], object]
) -> None:
    bench.make(FIRST)

    _answer(start(bench))

    # Each saves its first row for the coding lane, which must look.
    assert bench.chat.service.woken == ["lanes"]
    assert bench.chat.hub.waiting_told == 1


# code.carry_on


def test_a_new_session_in_a_copy_asks_for_that_copy_as_it_was_made(
    bench: CodeBench,
) -> None:
    bench.make(FIRST)

    answer = _answer(_carry_on(bench))

    ask = WorkspaceAsk(FIRST, code_request())
    assert bench.asks() == [(STARTED, TEXT, ask, False)]
    assert answer["message"] == inbound_event_id("mac", "req-1")


def test_a_private_copy_is_carried_on_only_in_a_private_session(
    bench: CodeBench,
) -> None:
    bench.make(FIRST, private=True)
    bench.make(THIRD)

    _refused(_carry_on(bench, FIRST, private=False), "private_stays", PRIVATE)
    _refused(_carry_on(bench, THIRD, private=True), "private_stays", NOT_PRIVATE)
    assert bench.asks() == []
    _answer(_carry_on(bench, FIRST, private=True))
    assert [private for *_, private in bench.asks()] == [True]


def test_a_copy_an_open_run_holds_is_refused(bench: CodeBench) -> None:
    bench.make(FIRST)
    bench.holders = {FIRST: OTHER}

    _refused(_carry_on(bench), "copy_held", HELD)
    bench.holders = None
    _refused(_carry_on(bench), "not_ready", HOLDERS_UNKNOWN)

    assert bench.asks() == []


def test_a_copy_that_cannot_be_carried_on_says_why(bench: CodeBench) -> None:
    bench.make(FIRST)
    run(bench.workspace.discard(FIRST))
    (bench.root / "copies" / "copies" / THIRD).mkdir(parents=True)

    _refused(_carry_on(bench, FIRST), "no_such", DISCARDED)
    _refused(_carry_on(bench, THIRD), "copy_problem", UNFINISHED)
    _refused(_carry_on(bench, "w" + "9" * 16), "no_such", NO_COPY)
    _refused(_carry_on(bench, "not an id/.."), "no_such", NO_COPY)
    bench.workspace.workspaces = failing(GIT_GONE)  # type: ignore[method-assign]
    said = NOT_READ.format(message="git is gone.")
    _refused(_carry_on(bench, FIRST), "copy_problem", said)
    # An id that breaks the rule is never looked for.
    _refused(_carry_on(bench, "not an id/.."), "no_such", NO_COPY)
    bench.coding_on = False
    _refused(_carry_on(bench, FIRST), "no_such", NO_COPY)

    assert bench.asks() == []
