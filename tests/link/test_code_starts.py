"""You start a coding session, a review, or a session in an old copy, on the link."""

import base64
import dataclasses
from collections.abc import Callable
from pathlib import Path
from typing import cast

import pytest

from lamplighter.adapters.in_memory import InMemoryRepoHost, InMemoryWorkspace
from lamplighter.app.draft_in_use import VersionStores
from lamplighter.app.link import OwnParts
from lamplighter.app.link.code_starts import (
    BASE_OF_ONE,
    DISCARDED,
    FROM_ANOTHER_MODEL,
    HELD,
    HOLDERS_UNKNOWN,
    HOW_MANY_REPOS,
    NO_COPY,
    NO_GITHUB,
    NO_PULL,
    NO_REPO,
    NOT_A_BRANCH,
    NOT_READ,
    REVIEW_TEXT,
    UNFINISHED,
)
from lamplighter.app.link.coding import ACTS
from lamplighter.app.link.files import FileParts, file_add
from lamplighter.app.link.images import IMAGE_NOT_HERE, ImageParts, image_add
from lamplighter.app.link.link_coding import Copies, LinkCoding
from lamplighter.app.link.linked import GOES_OUT
from lamplighter.app.link.mac_rows import CAP_REACHED, LOCAL_MODEL_DOWN
from lamplighter.app.link.wire_memory import MemoryParts
from lamplighter.app.link.wire_models import ModelsParts
from lamplighter.app.readers import FactReader
from lamplighter.core import NoCoding
from lamplighter.core.event_types import CHAT_SENT_OUT, MODE_CHANGED
from lamplighter.core.session_model import model_now
from lamplighter.ports import (
    MOST_TOGETHER,
    Failure,
    HostedRepo,
    HowToAnswer,
    PullAsk,
    RepoHost,
    WorkspaceAsk,
    WorkspaceRequest,
    inbound_event_id,
    joined_name,
    repos_in,
    session_id_for,
    session_workspace_id,
    side_log_id,
)
from lamplighter.ports import owner_records as records
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_link import Refusal
from tests.link.chat_kit import CLIENT, ChatBench, chat_bench, local_first, run
from tests.link.copies_kit import FIRST, GIT_GONE, THIRD, failing
from tests.link.memory_link import memory_bench
from tests.link.version_kit import version_link, version_stores
from tests.made_up_images import png
from tests.memory_kit import by_command
from tests.settings_text import with_local
from tests.things_kit import things_with
from tests.workspace_kit import CODE_RULES, REPOS, code_request

TEXT = "Add a made-up discount."
STARTED = session_id_for("mac", "req-1")
OTHER = "b" * 64
# A repository picked on GitHub, which the settings do not name.
HOSTED = "made-up/garden"
# Two more, picked together.
BOTH = joined_name(("made-up/site", "made-up/catalogue"))


@dataclasses.dataclass
class CodeBench:
    """The chat bench with coding wired: made-up copies, their holders, the repos."""

    chat: ChatBench
    workspace: InMemoryWorkspace
    root: Path
    holders: dict[str, str] | None = dataclasses.field(default_factory=dict[str, str])
    coding_on: bool = True
    host: RepoHost | NoCoding = dataclasses.field(
        default_factory=lambda: InMemoryRepoHost((HostedRepo(HOSTED, "trunk", True),))
    )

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
                entry.inbound.kept_here,
            )
            for entry in pending
        ]

    def make(self, workspace_id: str, kept_here: bool = False) -> None:
        request = dataclasses.replace(code_request(), kept_here=kept_here)
        made = run(self.workspace.create(workspace_id, request, "2026-12-01T09:00:00Z"))
        assert not isinstance(made, Failure), made

    def copies(self) -> Copies | None:
        if not self.coding_on:
            return None
        return Copies(
            self.workspace,
            dict.fromkeys(("shop", "notes", HOSTED, BOTH), CODE_RULES),
            {"shop": "main", "notes": "trunk"},
            {"shop": "made-up/shop", HOSTED: HOSTED},
        )


@pytest.fixture
def bench(tmp_path: Path) -> CodeBench:
    chat = chat_bench(tmp_path)
    workspace = InMemoryWorkspace(tmp_path / "copies", REPOS, {"shop": CODE_RULES})
    made = CodeBench(chat, workspace, tmp_path)
    coding = LinkCoding(
        copies=made.copies, holders=lambda: made.holders, host=lambda: made.host
    )
    # Coding's parts beside the chat's own, which the new session's plan reads.
    images = chat.context.own.get(ImageParts)
    files = chat.context.own.get(FileParts)
    version = chat.context.own.get(VersionStores)
    models = chat.context.own.get(ModelsParts)
    own = OwnParts([chat.parts, coding, images, files, version, models])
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
    send_out: bool = False,
    mode: records.PermissionMode | None = "ask",
    images: tuple[str, ...] | None = None,
    files: tuple[str, ...] | None = None,
    links: tuple[str, ...] | None = None,
    model: str | None = None,
    thinking: records.Thinking | None = None,
    answers: records.AnswerStyle | None = None,
) -> object:
    params = records.CodeStartParams(
        repos=(repo,),
        base=base,
        send_out=send_out,
        text=TEXT,
        mode=mode,
        images=images,
        files=files,
        links=links,
        model=model,
        thinking=thinking,
        answers=answers,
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
    bench: CodeBench, workspace: str = FIRST, send_out: bool = False
) -> object:
    params = records.CodeCarryOnParams(
        workspace=workspace, send_out=send_out, text=TEXT, request_id="req-1"
    )
    return bench.act("code.carry_on", params)


def _modes_saved(bench: CodeBench) -> list[JsonObject]:
    side = bench.chat.events(side_log_id(STARTED))
    return [event.payload for event in side if event.type == MODE_CHANGED]


# code.start


def test_a_coding_start_saves_its_first_message_asking_for_a_new_copy(
    bench: CodeBench,
) -> None:
    local_first(bench.chat)
    answer = _answer(_start(bench, base="discount"))

    request = WorkspaceRequest(
        repo="shop",
        base="discount",
        head=None,
        mode="code",
        pull=None,
        kept_here=True,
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


def test_a_coding_start_is_answered_as_you_say_and_else_as_new_chats_are(
    bench: CodeBench,
) -> None:
    held = bench.chat.context.settings.held
    held.put(dataclasses.replace(held.get(), default_answers="explain"))
    session = _answer(_start(bench, thinking="deep"))["session"]
    assert isinstance(session, dict)
    assert (session["thinking"], session["answers"]) == ("deep", "explain")
    pending = run(bench.chat.inbox.pending())
    assert not isinstance(pending, Failure)
    assert pending[0].inbound.how == HowToAnswer(thinking="deep", answers="explain")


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


def _with_facts(bench: CodeBench, kept_here: bool) -> None:
    fact = by_command("m-0123456789ab", "Tea is green.", kept_here=kept_here)
    memory = memory_bench(fact).context.own.get(MemoryParts)
    own = bench.chat.context.own
    kept = [
        own.get(kind) for kind in (LinkCoding, ImageParts, FileParts, VersionStores)
    ]
    things = things_with({"fact": FactReader(memory.store)})
    models = bench.chat.context.own.get(ModelsParts)
    parts = OwnParts([bench.chat.parts, *kept, things, models])
    bench.chat.context = dataclasses.replace(bench.chat.context, own=parts)


def test_a_coding_start_carries_what_it_links(bench: CodeBench) -> None:
    _with_facts(bench, kept_here=False)
    _answer(_start(bench, links=("lamplighter://fact/m-0123456789ab",)))
    pending = run(bench.chat.inbox.pending())
    assert not isinstance(pending, Failure), pending
    ((link,),) = [entry.inbound.links for entry in pending]
    assert link.shown == "Tea is green."


def test_a_coding_start_elsewhere_links_what_is_kept_here_with_your_yes(
    bench: CodeBench,
) -> None:
    _with_facts(bench, kept_here=True)
    links = ("lamplighter://fact/m-0123456789ab",)
    _refused(_start(bench, links=links), "goes_out", GOES_OUT)
    assert bench.asks() == []
    _answer(_start(bench, links=links, send_out=True))
    assert [kept for *_, kept in bench.asks()] == [False]


def test_a_coding_start_here_links_what_is_kept_here_unasked(bench: CodeBench) -> None:
    _with_facts(bench, kept_here=True)
    local_first(bench.chat)
    _answer(_start(bench, links=("lamplighter://fact/m-0123456789ab",)))
    assert [kept for *_, kept in bench.asks()] == [True]


def test_a_coding_start_carries_the_files_it_names(bench: CodeBench) -> None:
    data = b"Make the made-up button green."
    params = records.FileAddParams(
        upload="up-1",
        name="ask.md",
        size=len(data),
        offset=0,
        base64=base64.b64encode(data).decode("ascii"),
    )
    added = run(file_add(bench.chat.context, params))
    assert isinstance(added, records.FileAddReturns) and added.file, added

    _answer(_start(bench, files=(added.file.blob.id,)))

    pending = run(bench.chat.inbox.pending())
    assert not isinstance(pending, Failure), pending
    ((file,),) = [entry.inbound.files for entry in pending]
    assert (file.file.name, file.shown) == ("ask.md", data.decode())


def test_a_coding_start_that_names_no_ready_image_starts_nothing(
    bench: CodeBench,
) -> None:
    _refused(_start(bench, images=("a" * 64,)), "no_such", IMAGE_NOT_HERE)
    assert bench.asks() == []


def _with_models(bench: CodeBench) -> None:
    # Settings in use that name a model on this Mac and one whose key is not
    # there, which the start reads to see that the picked one can answer.
    stores = version_stores(bench.root, with_local())
    version_link(bench.root, stores=stores).draft_put_in_use()
    models = ModelsParts(health=dict, down=dict, has_key=lambda name: False)
    own = bench.chat.context.own
    parts = [bench.chat.parts, own.get(LinkCoding), own.get(ImageParts)]
    bench.chat.context = dataclasses.replace(
        bench.chat.context, own=OwnParts([*parts, stores, models])
    )


def test_a_coding_start_is_answered_by_the_model_it_names(bench: CodeBench) -> None:
    _with_models(bench)
    session = _answer(_start(bench, model="local"))["session"]
    assert cast(JsonObject, session)["model"] == "local"
    assert run(model_now(STARTED, bench.chat.log)) == "local"


def test_a_coding_start_on_a_model_it_cannot_use_is_refused(bench: CodeBench) -> None:
    _with_models(bench)
    for model, why in (("frontier", "no_key"), ("gone", "changed_since_shown")):
        found = _start(bench, model=model)
        assert isinstance(found, Refusal), found
        assert found.reason == why
    assert bench.asks() == []


def test_a_repeat_of_a_coding_start_asks_for_no_second_copy(bench: CodeBench) -> None:
    first = _answer(_start(bench))

    assert _answer(_start(bench)) == first
    assert len(bench.asks()) == 1


def test_a_repository_that_is_not_there_is_refused(bench: CodeBench) -> None:
    _refused(
        _start(bench, repo="garden"), "no_such_repo", NO_REPO.format(repo="garden")
    )
    bench.coding_on = False
    _refused(_start(bench), "no_such_repo", NO_REPO.format(repo="shop"))

    assert bench.asks() == [] and bench.chat.requests() == 0


def test_a_skill_picked_for_the_first_message_goes_with_it(bench: CodeBench) -> None:
    params = records.CodeStartParams(
        repos=("shop",), text=TEXT, skill="tidy-up", request_id="req-1"
    )
    _answer(bench.act("code.start", params))

    pending = run(bench.chat.inbox.pending())
    assert not isinstance(pending, Failure), pending
    assert [entry.inbound.skill for entry in pending] == ["tidy-up"]


def _start_in(
    bench: CodeBench, *repos: str, base: str | None = None, request_id: str = "req-1"
) -> object:
    params = records.CodeStartParams(
        repos=repos, base=base, text=TEXT, request_id=request_id
    )
    return bench.act("code.start", params)


def test_a_start_in_several_repositories_asks_for_one_copy_of_them(
    bench: CodeBench,
) -> None:
    # In whatever order they were picked, and picked twice, it is one copy.
    _answer(_start_in(bench, "made-up/site", "made-up/catalogue", "made-up/site"))

    ((_, _, ask, _),) = bench.asks()
    assert ask is not None and ask.request is not None
    assert (ask.request.repo, ask.request.base) == (BOTH, None)


def test_a_start_in_none_in_too_many_or_at_a_base_of_several_is_refused(
    bench: CodeBench,
) -> None:
    many = [f"made-up/site-{number}" for number in range(MOST_TOGETHER + 1)]
    _refused(_start_in(bench), "bad_request", HOW_MANY_REPOS)
    _refused(_start_in(bench, *many), "bad_request", HOW_MANY_REPOS)
    both = _start_in(bench, *repos_in(BOTH), base="main")
    _refused(both, "bad_request", BASE_OF_ONE)
    assert bench.asks() == []


def test_a_start_that_names_one_that_is_not_there_makes_no_copy(
    bench: CodeBench,
) -> None:
    refused = _start_in(bench, "made-up/site", "garden")
    _refused(refused, "no_such_repo", NO_REPO.format(repo="made-up/site, garden"))
    assert bench.asks() == []


def test_at_the_cap_the_coding_session_is_saved_and_the_answer_says_so(
    bench: CodeBench,
) -> None:
    bench.chat.day.runs = 10

    refused = _refused(_start(bench), "cap_reached", CAP_REACHED)

    assert refused.effect == "done" and len(bench.asks()) == 1


def test_a_coding_start_kept_here_with_the_local_model_down_is_saved_and_told(
    bench: CodeBench,
) -> None:
    bench.chat.service.local_model_up = False

    local_first(bench.chat)
    _refused(_start(bench), "local_model_down", LOCAL_MODEL_DOWN)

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


def test_a_review_on_github_is_against_the_default_branch_github_says(
    bench: CodeBench,
) -> None:
    _answer(_review(bench, repo=HOSTED))

    [(_, _, ask, _)] = bench.asks()
    assert ask is not None and ask.review == PullAsk(HOSTED, 7, "trunk")


def test_a_review_whose_default_branch_cannot_be_read_is_refused_with_why(
    bench: CodeBench,
) -> None:
    bench.host = InMemoryRepoHost(())
    said = NO_REPO.format(repo=HOSTED)
    _refused(_review(bench, repo=HOSTED), "no_such_repo", said)
    bench.host = InMemoryRepoHost(GIT_GONE)
    _refused(_review(bench, repo=HOSTED), "not_ready", GIT_GONE.message)
    bench.host = NoCoding("No made-up copy can be made.")
    said = "No made-up copy can be made."
    _refused(_review(bench, repo=HOSTED), "not_ready", said)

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


def test_a_copy_kept_here_is_carried_on_elsewhere_only_with_your_yes(
    bench: CodeBench,
) -> None:
    bench.make(FIRST, kept_here=True)

    _refused(_carry_on(bench, FIRST), "goes_out", GOES_OUT)
    assert bench.asks() == []
    _answer(_carry_on(bench, FIRST, send_out=True))
    assert [kept for *_, kept in bench.asks()] == [False]
    side = bench.chat.events(side_log_id(STARTED))
    assert CHAT_SENT_OUT in [event.type for event in side]


def test_a_session_kept_here_carries_on_only_a_copy_kept_here(
    bench: CodeBench,
) -> None:
    bench.make(FIRST, kept_here=True)
    bench.make(THIRD)
    local_first(bench.chat)

    refused = _carry_on(bench, THIRD)
    _refused(refused, "copy_problem", FROM_ANOTHER_MODEL)
    assert bench.asks() == []
    _answer(_carry_on(bench, FIRST))
    assert [kept for *_, kept in bench.asks()] == [True]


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
