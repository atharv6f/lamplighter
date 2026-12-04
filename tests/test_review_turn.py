"""A review session in the worker: its start, then its first run in its copy."""

import asyncio
import dataclasses
from collections.abc import Awaitable, Callable, Mapping
from pathlib import Path

import pytest

from lamplighter.adapters import ScriptedReply
from lamplighter.adapters.in_memory import (
    InMemoryRepoRemote,
    InMemoryTestRunner,
    InMemoryWorkspace,
    MadeUpPull,
    MadeUpRepo,
    MadeUpStage,
)
from lamplighter.core.coding_refusal import TURNED_AWAY, refusal_end
from lamplighter.core.coding_spec import ReviewOf, review_spec
from lamplighter.core.coding_start import RETRY_AFTER, REVIEW_STOPPED
from lamplighter.core.event_types import SESSION_STARTED
from lamplighter.core.review_start import (
    MOVED,
    NO_GITHUB,
    PREPARED_SUFFIX,
    ReviewStartParts,
)
from lamplighter.core.review_text import review_text
from lamplighter.core.run_turn import CUT_REPLY
from lamplighter.core.session_copy import kept_handle
from lamplighter.ports import (
    RUN_END,
    USER_MESSAGE,
    Event,
    Failure,
    Inbound,
    PullAsk,
    PullHeads,
    TextPart,
    WorkspaceAsk,
    WorkspaceHandle,
    WorkspaceRequest,
    from_stored,
    inbound_event_id,
    review_rules,
    visible_text,
)
from tests.contract.remotes import FORK, OWN
from tests.loop_kit import MAX_RECORD_BYTES, in_memory, in_order
from tests.model_by_request import ModelByRequest
from tests.question_kit import DONE, asks, put, scene_of
from tests.run_history import SPEC
from tests.test_coding_start import (
    LIMITS,
    ONE,
    PASSED,
    USAGE,
    CopyPorts,
    FailingPorts,
    Service,
    copies_of,
    ends_of,
    gaps,
    notices,
    parts_of,
    refusal,
    runs_started,
    stop_of,
    types_of,
    wall_of,
    yes_to,
)
from tests.test_service_worker import ASKING, chat
from tests.waiting_clock import JumpingClock
from tests.workspace_kit import CODE_RULES, SHOP, SHOP_FORK

ASKED = WorkspaceAsk(ONE, None, PullAsk("shop", OWN, "main"))
GITHUB = "made-up-owner/shop"


class FailingRemote(InMemoryRepoRemote):
    """A remote whose fetches fail as given, then fetch, noting when each was tried."""

    def __init__(
        self,
        repos: Mapping[str, MadeUpRepo],
        pulls: Mapping[int, MadeUpPull],
        stage: MadeUpStage,
        failures: list[Failure],
        clock: JumpingClock,
    ) -> None:
        super().__init__(repos, {"shop": pulls}, stage=stage)
        self.failures = failures
        self.clock = clock
        self.tried_at: list[float] = []
        # Done at each fetch before it fetches, as a message you send then.
        self.during: Callable[[], Awaitable[None]] | None = None

    async def fetch_pull(
        self, repo: str, number: int, base_branch: str, workspace_id: str
    ) -> PullHeads | Failure:
        self.tried_at.append(self.clock.monotonic())
        if self.during is not None:
            await self.during()
        if self.failures:
            return self.failures.pop(0)
        return await super().fetch_pull(repo, number, base_branch, workspace_id)


def review_service(
    tmp_path: Path,
    failures: list[Failure] | None = None,
    workspace_type: type[InMemoryWorkspace] = InMemoryWorkspace,
    tools_failures: list[Failure] | None = None,
    github: Mapping[str, str] | None = None,
) -> tuple[Service, FailingRemote, InMemoryTestRunner, FailingPorts]:
    clock = JumpingClock()
    loop = in_memory(ModelByRequest(in_order(*[DONE] * 10)), clock)
    repos = {"shop": MadeUpRepo({**SHOP.branches, "fork-7": SHOP_FORK})}
    pulls = {
        OWN: MadeUpPull("discount", own=True),
        FORK: MadeUpPull("fork-7", own=False),
    }
    stage = MadeUpStage()
    remote = FailingRemote(repos, pulls, stage, failures or [], clock)
    workspace = workspace_type(tmp_path / "copies", repos, {"shop": CODE_RULES}, stage)
    runner = InMemoryTestRunner(lambda _: PASSED)
    shown = FailingPorts(loop.deps, tools_failures or [], clock)
    parts = parts_of(
        workspace,
        ReviewStartParts(
            remote, runner, {"shop": GITHUB} if github is None else github
        ),
    )
    return Service(loop, coding=parts, copies=copies_of(shown)), remote, runner, shown


def asking_review(tmp_path: Path, github: dict[str, str]) -> Service:
    """A service whose review's run asks for a yes before its put."""
    clock = JumpingClock()
    scene = scene_of(asks(put("notes", "made-up")), clock=clock)
    repos = {"shop": MadeUpRepo(SHOP.branches)}
    pulls = {OWN: MadeUpPull("discount", own=True)}
    stage = MadeUpStage()
    remote = FailingRemote(repos, pulls, stage, [], clock)
    workspace = InMemoryWorkspace(
        tmp_path / "copies", repos, {"shop": CODE_RULES}, stage
    )
    runner = InMemoryTestRunner(lambda _: PASSED)
    parts = parts_of(workspace, ReviewStartParts(remote, runner, github))
    ports = CopyPorts(scene.loop.deps)
    return Service(scene.loop, spec=ASKING, coding=parts, copies=copies_of(ports))


def review_row(pull: int = OWN) -> Inbound:
    ask = dataclasses.replace(ASKED, review=PullAsk("shop", pull, "main"))
    row = chat("n1", "sess-a", "telegram", "2026-11-29T10:00:00.000Z")
    return dataclasses.replace(
        row, text=f"[Review pull request #{pull} of shop.]", workspace=ask
    )


def messages(events: tuple[Event, ...]) -> list[Event]:
    return [event for event in events if event.type == USER_MESSAGE]


def test_a_review_s_first_run_works_in_the_fetched_copy(tmp_path: Path) -> None:
    made, _, runner, shown = review_service(tmp_path)

    async def scenario() -> tuple[Event, ...]:
        await made.say(review_row())
        await made.work_until(lambda: bool(made.phone.sent))
        return await made.events("sess-a")

    events = asyncio.run(scenario())
    handle = shown.asked[0]
    assert (handle.workspace_id, handle.mode, handle.pull) == (ONE, "review", OWN)
    (started,) = runs_started(events)
    assert started.payload["workspace"] == kept_handle(handle)
    # Each later run asks for the fetched copy, not for the first row's ask.
    asked = from_stored(WorkspaceAsk, started.payload["asked"])
    assert asked.request is not None and asked.request.head == handle.head
    # The run starts with your words, then the pull request as the
    # harness put it, which is someone else's.
    yours, theirs = messages(events)
    assert yours.payload["text"] == f"[Review pull request #{OWN} of shop.]"
    text = theirs.payload["text"]
    assert isinstance(text, str) and text.startswith(f"[Pull request #{OWN} of shop")
    assert theirs.payload["outside"] is True
    assert theirs.event_id == inbound_event_id("telegram", "n1" + PREPARED_SUFFIX)
    assert len(runner.jobs) == 1
    assert asyncio.run(made.loop.inbox.pending()) == ()


def test_a_review_s_run_has_the_review_spec(tmp_path: Path) -> None:
    made, _, _, shown = review_service(tmp_path)

    async def scenario() -> tuple[Event, ...]:
        await made.say(review_row())
        await made.work_until(lambda: bool(made.phone.sent))
        return await made.events("sess-a")

    events = asyncio.run(scenario())
    handle = shown.asked[0]
    (started,) = runs_started(events)
    review = ReviewOf(PullAsk("shop", OWN, "main"), GITHUB, review_rules(CODE_RULES))
    expected = review_spec(SPEC, handle, review, LIMITS, wall_of(handle))
    assert started.payload["config_id"] == expected.config_id
    # The model reads the review text, not the coding text.
    (model,) = shown.models
    system = model.requests[0].system
    assert review_text(review.ask, GITHUB) in system
    assert not any(text.startswith("You are working in a copy") for text in system)


def test_a_review_s_reply_shows_each_hidden_character(tmp_path: Path) -> None:
    made, _, _, shown = review_service(tmp_path)
    shown.reply = ScriptedReply((TextPart(text="Fine.\u200b"),), "end", USAGE)

    async def scenario() -> None:
        await made.say(review_row())
        await made.work_until(lambda: bool(made.phone.sent))

    asyncio.run(scenario())
    (reply,) = made.phone.sent
    assert reply.text.startswith("Fine.⟨U+200B⟩")


# Half of what a record holds once 65,536 bytes are left for the footer:
# a shown text saves as JSON to at most twice its bytes.
HALF_RECORD = (MAX_RECORD_BYTES - 65_536) // 2


@pytest.mark.parametrize("hidden", [10_000, 30_000])
def test_a_review_s_reply_that_grows_too_large_is_cut_with_a_note(
    tmp_path: Path, hidden: int
) -> None:
    # Each zero-width space is 3 bytes and grows to 12 once shown. The
    # shown reply keeps to half the record's room, or to the reply's own
    # size when that is larger, so it still fits in a record.
    made, _, _, shown = review_service(tmp_path)
    shown.reply = ScriptedReply((TextPart(text="\u200b" * hidden),), "end", USAGE)

    async def scenario() -> None:
        await made.say(review_row())
        await made.work_until(lambda: bool(made.phone.sent))

    asyncio.run(scenario())
    (reply,) = made.phone.sent
    # The sent reply adds the run's footers after the note.
    kept, footers = reply.text.split(CUT_REPLY)
    assert kept.startswith("⟨U+200B⟩") and footers.startswith("\n\n[Check:")
    room = max(HALF_RECORD, 3 * hidden) - len(CUT_REPLY.encode("utf-8"))
    # The cut drops only whole shown code points, of 12 bytes each.
    assert room - 12 < len(kept.encode("utf-8")) <= room


def test_a_long_review_reply_with_a_hidden_character_keeps_its_end(
    tmp_path: Path,
) -> None:
    # Longer than 65,536 bytes once shown, and still within what a record
    # holds: nothing of it is cut.
    text = "a" * (HALF_RECORD - 100) + "\u200b Last finding."
    made, _, _, shown = review_service(tmp_path)
    shown.reply = ScriptedReply((TextPart(text=text),), "end", USAGE)

    async def scenario() -> None:
        await made.say(review_row())
        await made.work_until(lambda: bool(made.phone.sent))

    asyncio.run(scenario())
    (reply,) = made.phone.sent
    assert reply.text.startswith(visible_text(text) + "\n\n[Check:")


def test_a_review_of_a_repository_with_no_github_name_ends_with_a_notice(
    tmp_path: Path,
) -> None:
    async def scenario() -> tuple[Event, ...]:
        await made.say(review_row())
        await made.work_until(lambda: bool(made.phone.sent))
        return await made.events("sess-a")

    made, remote, _, shown = review_service(tmp_path, github={})
    events = asyncio.run(scenario())
    assert notices(made) == [refusal(NO_GITHUB.format(repo="shop"))]
    # Refused before its start: nothing fetched, no copy made.
    assert remote.tried_at == [] and shown.asked == []
    assert runs_started(events) == []
    assert not any(model.requests for model in shown.models)
    assert asyncio.run(made.loop.inbox.pending()) == ()


def test_a_review_s_open_run_whose_github_name_went_ends_with_a_notice(
    tmp_path: Path,
) -> None:
    github = {"shop": GITHUB}
    made = asking_review(tmp_path, github)

    async def scenario() -> tuple[Event, ...]:
        await made.say(review_row())
        await made.work_until(lambda: bool(made.ready.parked) and bool(made.phone.sent))
        # The settings lose the name while the run waits for your yes.
        github.clear()
        await made.say(yes_to(made, "sess-a"))
        await made.work_until(lambda: len(made.phone.sent) >= 2)
        return await made.events("sess-a")

    events = asyncio.run(scenario())
    (_, ended) = made.phone.sent
    assert ended.text.startswith(refusal_end(NO_GITHUB.format(repo="shop")).text)
    assert ends_of(events) == [("failed", "workspace")]


def test_a_fetch_that_needs_your_sign_in_ends_the_review_with_a_notice(
    tmp_path: Path,
) -> None:
    signed_out = Failure(
        kind="needs_user",
        effect="none",
        message="Sign in to GitHub again.",
        source="test",
    )
    made, remote, _, shown = review_service(tmp_path, [signed_out])

    async def scenario() -> None:
        await made.say(review_row())
        await made.work_until(lambda: bool(made.phone.sent))

    asyncio.run(scenario())
    assert notices(made) == [refusal("Sign in to GitHub again.")]
    assert len(remote.tried_at) == 1
    assert shown.asked == []
    assert types_of(asyncio.run(made.events("sess-a"))) == [SESSION_STARTED]
    assert asyncio.run(made.loop.inbox.pending()) == ()


def test_a_fetch_that_fails_is_tried_again_after_a_wait(tmp_path: Path) -> None:
    offline = Failure(
        kind="unavailable",
        effect="none",
        message="The network is down.",
        source="test",
    )
    made, remote, _, shown = review_service(tmp_path, [offline])

    async def scenario() -> None:
        await made.say(review_row())
        await made.work_until(lambda: bool(made.phone.sent), most_s=3600)

    asyncio.run(scenario())
    (gap,) = gaps(remote.tried_at)
    wait = RETRY_AFTER[0].total_seconds()
    assert wait <= gap <= wait + 15
    assert shown.asked and shown.asked[0].mode == "review"
    assert notices(made) == []


def test_a_stop_while_the_review_starts_ends_it_before_it_runs(
    tmp_path: Path,
) -> None:
    made, remote, runner, shown = review_service(tmp_path)

    async def send_a_stop() -> None:
        await made.say(stop_of("s1", "sess-a", "2026-11-29T10:00:01.000Z"))

    remote.during = send_a_stop

    async def scenario() -> tuple[Event, ...]:
        await made.say(review_row())
        await made.work_until(lambda: bool(made.phone.sent))
        # A later message is turned away, not run outside the copy.
        later = chat("n2", "sess-a", "telegram", "2026-11-29T10:00:02.000Z")
        await made.say(later)
        await made.work_until(lambda: len(made.phone.sent) >= 2)
        return await made.events("sess-a")

    events = asyncio.run(scenario())
    assert notices(made) == [refusal(REVIEW_STOPPED), TURNED_AWAY]
    assert runs_started(events) == [] and messages(events) == []
    assert model_of(made).requests == []
    # The start ran once and its copy is kept, with no turn in it.
    assert len(remote.tried_at) == 1 and len(runner.jobs) == 1
    assert shown.asked == []
    assert asyncio.run(made.loop.inbox.pending()) == ()


def test_a_stop_while_the_fetch_waits_to_be_tried_again_ends_the_review(
    tmp_path: Path,
) -> None:
    offline = Failure(
        kind="unavailable",
        effect="none",
        message="The network is down.",
        source="test",
    )
    made, remote, runner, _ = review_service(tmp_path, [offline])

    async def send_a_stop() -> None:
        await made.say(stop_of("s1", "sess-a", "2026-11-29T10:00:01.000Z"))
        remote.during = None

    remote.during = send_a_stop

    async def scenario() -> None:
        await made.say(review_row())
        await made.work_until(lambda: bool(made.phone.sent), most_s=3600)

    asyncio.run(scenario())
    # The stop does not wait out the retry: the fetch is not tried again.
    assert notices(made) == [refusal(REVIEW_STOPPED)]
    assert made.loop.clock.monotonic() < RETRY_AFTER[0].total_seconds()
    assert len(remote.tried_at) == 1 and runner.jobs == []
    assert asyncio.run(made.loop.inbox.pending()) == ()


def test_a_stop_sent_before_the_review_waits_out_a_failed_fetch(
    tmp_path: Path,
) -> None:
    offline = Failure(
        kind="unavailable",
        effect="none",
        message="The network is down.",
        source="test",
    )
    made, remote, _, shown = review_service(tmp_path, [offline])
    stop = stop_of("s0", "sess-a", "2026-11-29T09:59:59.000Z")

    async def scenario() -> None:
        await made.say(stop, review_row())
        await made.work_until(lambda: bool(made.phone.sent), most_s=3600)

    asyncio.run(scenario())
    # The stop came before the review's first message, so it is not the
    # review's: the fetch is tried again after the wait, not at once.
    (gap,) = gaps(remote.tried_at)
    assert gap >= RETRY_AFTER[0].total_seconds()
    assert notices(made) == []
    assert shown.asked and shown.asked[0].mode == "review"


def test_a_stop_after_a_kill_that_cut_off_the_review_s_first_run_ends_that_run(
    tmp_path: Path,
) -> None:
    made, _, _, _ = review_service(tmp_path)
    broken = Failure(
        kind="unavailable", effect="none", message="Made-up.", source="test"
    )
    mark_routed = made.loop.inbox.mark_routed

    async def refuse(inbox_id: int, session_id: str, seq: int) -> Failure:
        del inbox_id, session_id, seq
        return broken

    async def scenario() -> tuple[Event, ...]:
        await made.say(review_row())
        # The first run's batch is saved, and the worker ends before its
        # rows are marked, as a kill there would leave them.
        made.loop.inbox.mark_routed = refuse  # type: ignore[method-assign]  # see above
        assert await asyncio.wait_for(made.worker.run(), 5) == broken
        made.loop.inbox.mark_routed = mark_routed  # type: ignore[method-assign]
        assert runs_started(await made.events("sess-a"))
        await made.say(stop_of("s1", "sess-a", "2026-11-29T10:00:01.000Z"))
        after = Service(made.loop, coding=made.coding, copies=made.copies)
        await after.work_until(lambda: bool(after.phone.sent))
        made.phone.sent.extend(after.phone.sent)
        return await made.events("sess-a")

    events = asyncio.run(scenario())
    # The stop is the run's to take: it ends it as cancelled, and the
    # session is not closed as a review stopped before it began.
    assert not any(REVIEW_STOPPED in text for text in notices(made))
    assert TURNED_AWAY not in notices(made)
    (ended,) = [event for event in events if event.type == RUN_END]
    assert ended.payload["reason"] == "cancelled"


def test_a_review_that_started_after_a_failed_fetch_counts_failures_anew(
    tmp_path: Path,
) -> None:
    offline = Failure(
        kind="unavailable",
        effect="none",
        message="The network is down.",
        source="test",
    )
    no_tools = Failure(
        kind="unavailable", effect="none", message="Made-up.", source="test"
    )
    made, _, _, ports = review_service(tmp_path, [offline], tools_failures=[no_tools])

    async def scenario() -> None:
        await made.say(review_row())
        await made.work_until(lambda: bool(made.phone.sent), most_s=3600)

    asyncio.run(scenario())
    # The start worked in between, so the tools not had are the first
    # failure in a row, and wait the first wait, not the second.
    (gap,) = gaps(ports.tried_at)
    wait = RETRY_AFTER[0].total_seconds()
    assert wait <= gap <= wait + 15
    assert notices(made) == []


def model_of(made: Service) -> ModelByRequest:
    model = made.loop.model
    assert isinstance(model, ModelByRequest)
    return model


class MovedOn(InMemoryWorkspace):
    """A workspace whose copy was made from an earlier fetch of the pull request."""

    async def create(
        self, workspace_id: str, request: WorkspaceRequest, now: str
    ) -> WorkspaceHandle | Failure:
        found = await super().create(workspace_id, request, now)
        if isinstance(found, Failure):
            return found
        return Failure(
            kind="conflict", effect="none", message="Made-up.", source="test"
        )


def test_a_pull_request_that_moved_ends_the_review_with_a_notice(
    tmp_path: Path,
) -> None:
    made, _, _, shown = review_service(tmp_path, workspace_type=MovedOn)

    async def scenario() -> None:
        await made.say(review_row())
        await made.work_until(lambda: bool(made.phone.sent))

    asyncio.run(scenario())
    assert notices(made) == [refusal(MOVED)]
    assert shown.asked == []
    assert asyncio.run(made.loop.inbox.pending()) == ()
