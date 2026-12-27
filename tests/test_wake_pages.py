"""A job that wakes on a page change: fetched pages compared with its last good run."""

import asyncio
import dataclasses
import hashlib
from collections.abc import Mapping

import pytest

from lamplighter.adapters import ScriptedTool, ScriptedTools
from lamplighter.adapters.in_memory import InMemoryJobLedger
from lamplighter.core import Turned, TurnEnd, WakePages, run_turn
from lamplighter.core.job_runs import job_of
from lamplighter.core.wake_pages import PageCheck, check_pages
from lamplighter.ports import (
    MOST_WAKE_EVIDENCE_CHARS,
    Event,
    Every,
    Failure,
    JsonObject,
    JsonValue,
    NewEvent,
    OccurrenceState,
    ScheduledJob,
    ToldLine,
    ToolResult,
    ToolSpec,
    WakeAnswer,
    job_hash,
    job_json,
    told_text,
)
from tests.loop_kit import Loop, in_memory, in_order
from tests.model_by_request import ModelByRequest
from tests.run_history import AT, SESSION, SPEC
from tests.test_job_check_step import job_brief
from tests.test_job_runs import row_of
from tests.test_run_rules import DONE
from tests.waiting_clock import JumpingClock

FEED = "https://example.com/made-up-feed"
NEWS = "https://example.com/made-up-news"
JOB = job_of(row_of())
PAGES = WakePages((FEED, NEWS), told_text(JOB), JOB.skill)
WAKING = dataclasses.replace(SPEC, wake=PAGES)
OLD_SESSION = "old-session"
FETCH = ToolSpec(
    name="web_fetch",
    description="Fetch a made-up page.",
    arguments_schema={"type": "object", "properties": {"url": {"type": "string"}}},
)


def page_text(url: str, body: str) -> str:
    return f"URL: {url}\nStatus: 200\nType: text/plain\n\n{body}"


def hashed(url: str, body: str) -> str:
    return hashlib.sha256(page_text(url, body).encode()).hexdigest()


@dataclasses.dataclass
class Scene:
    """A loop whose web gives these pages, and the job ledger beside it."""

    loop: Loop
    jobs: InMemoryJobLedger
    fetched: list[str]


@dataclasses.dataclass(frozen=True)
class AsksStop:
    """A page whose fetch asks the session to stop, then waits a minute."""


def scene_of(
    pages: Mapping[str, str | ToolResult | Failure | AsksStop], seconds: float = 0.0
) -> Scene:
    clock = JumpingClock()
    fetched: list[str] = []

    async def fetch(arguments: JsonObject) -> ToolResult | Failure:
        url = str(arguments.get("url"))
        fetched.append(url)
        if seconds:
            await clock.sleep(seconds)
        found = pages[url]
        if isinstance(found, AsksStop):
            loop.deps.running.ask_stop(SESSION)
            await clock.sleep(60.0)
            return ToolResult(page_text(url, "late"), is_error=False, effect="none")
        if isinstance(found, str):
            return ToolResult(page_text(url, found), is_error=False, effect="none")
        return found

    tools = ScriptedTools([ScriptedTool(FETCH, fetch)])
    loop = in_memory(ModelByRequest(in_order(DONE), clock), clock, tools)
    brief = job_brief()
    asyncio.run(loop.inbox.accept(brief))
    # The occurrence's row is claimed before its brief is put, as the tick
    # claims it: the session starts in the mode of the job it names.
    jobs = InMemoryJobLedger()
    claimed = dataclasses.replace(
        row_of(),
        key=brief.native_id,
        job_id="notes",
        due_at="2026-11-30T07:40:00.000Z",
        session_id=SESSION,
    )
    assert asyncio.run(jobs.record_tick([claimed], {}, [])) is None
    return Scene(loop, jobs, fetched)


def last_good(
    scene: Scene,
    pages: JsonValue,
    state: OccurrenceState = "ok",
    job: ScheduledJob = JOB,
) -> None:
    """Save an earlier occurrence of the job that ended so, with its wake check."""
    earlier = dataclasses.replace(
        row_of(),
        job_hash=job_hash(job_json(job)),
        job_json=job_json(job),
        key="notes@2026-11-30T07:35:00Z",
        job_id="notes",
        due_at="2026-11-30T07:35:00.000Z",
        session_id=OLD_SESSION,
    )
    assert asyncio.run(scene.jobs.record_tick([earlier], {}, [])) is None
    moved = scene.jobs.move(earlier.key, state, None, AT)
    assert asyncio.run(moved) is None
    payload: dict[str, JsonValue] = {"row_event": "e" * 64, "result": "wake"}
    payload["evidence"] = "."
    if pages is not None:
        payload["pages"] = pages
    checked = NewEvent(type="wake_checked", v=1, payload=payload, at=AT)
    assert asyncio.run(scene.loop.log.append(OLD_SESSION, (checked,), 0)) == 1


def turn(scene: Scene) -> Turned:
    deps = dataclasses.replace(scene.loop.deps, jobs=scene.jobs)
    return asyncio.run(run_turn(SESSION, WAKING, deps))


def checked(scene: Scene) -> Event:
    events = asyncio.run(scene.loop.log.read(SESSION, 0))
    assert not isinstance(events, Failure)
    (found,) = [event for event in events if event.type == "wake_checked"]
    return found


def kinds(scene: Scene) -> list[str]:
    events = asyncio.run(scene.loop.log.read(SESSION, 0))
    assert not isinstance(events, Failure)
    return [event.type for event in events]


SAME = {FEED: "two notes", NEWS: "no news"}
SAVED: JsonValue = [{"url": u, "hash": hashed(u, b)} for u, b in SAME.items()]


def test_the_first_time_has_nothing_to_compare_with_and_runs() -> None:
    scene = scene_of(SAME)
    ended = turn(scene)
    assert isinstance(ended, TurnEnd) and ended.reason == "done"
    found = checked(scene)
    assert found.payload == {
        "row_event": found.payload["row_event"],
        "result": "wake",
        "evidence": "No good run fetched these pages.",
        "pages": [
            {"url": FEED, "hash": hashed(FEED, "two notes")},
            {"url": NEWS, "hash": hashed(NEWS, "no news")},
        ],
    }
    # In the order of the job's file.
    assert scene.fetched == [FEED, NEWS]


def test_a_job_s_first_run_that_passed_is_worth_a_second_look() -> None:
    scene = scene_of(SAME)
    assert isinstance(turn(scene), TurnEnd)
    events = asyncio.run(scene.loop.log.read(SESSION, 0))
    assert not isinstance(events, Failure)
    (verdict,) = [event for event in events if event.type == "check_verdict"]
    (end,) = [event for event in events if event.type == "run_end"]
    assert verdict.payload["outcome"] == "pass"
    # The scene's row was claimed as a catch-up.
    assert end.payload["second_look"] == [
        {"reason": "ran_late"},
        {"reason": "first_after_change"},
    ]


def test_the_same_pages_as_the_last_good_run_are_nothing_new() -> None:
    scene = scene_of(SAME)
    last_good(scene, SAVED)
    assert turn(scene) is None
    assert kinds(scene) == ["session_started", "wake_checked"]
    found = checked(scene)
    assert found.payload["result"] == "nothing_new"
    assert found.payload["evidence"] == "No page has changed since the last good run."


def test_a_page_that_changed_wakes_the_job_and_is_named() -> None:
    scene = scene_of({FEED: "two notes", NEWS: "big news"})
    last_good(scene, SAVED)
    ended = turn(scene)
    assert isinstance(ended, TurnEnd) and ended.reason == "done"
    found = checked(scene)
    assert (found.payload["result"], found.payload["evidence"]) == (
        "wake",
        f"{NEWS} has changed.",
    )


@pytest.mark.parametrize(
    "pages",
    [
        # Another order, another list, none saved, or a form this code did
        # not write: each is no baseline.
        [
            {"url": NEWS, "hash": hashed(NEWS, "no news")},
            {"url": FEED, "hash": hashed(FEED, "two notes")},
        ],
        [{"url": FEED, "hash": hashed(FEED, "two notes")}],
        None,
        [
            {"url": FEED, "hash": hashed(FEED, "two notes")},
            "made-up",
            {"url": NEWS, "hash": hashed(NEWS, "no news")},
        ],
    ],
)
def test_other_pages_in_the_last_good_run_wake_the_job(pages: JsonValue) -> None:
    scene = scene_of(SAME)
    last_good(scene, pages)
    assert isinstance(turn(scene), TurnEnd)
    assert checked(scene).payload["result"] == "wake"


def test_a_job_with_a_new_name_or_time_is_compared_with_its_last_good_run() -> None:
    scene = scene_of(SAME)
    last_good(
        scene, SAVED, job=dataclasses.replace(JOB, name="Old", starts=(Every(60),))
    )
    assert turn(scene) is None
    assert checked(scene).payload["result"] == "nothing_new"


@pytest.mark.parametrize(
    "before",
    [
        dataclasses.replace(JOB, told=(ToldLine("Tell me something else."),)),
        dataclasses.replace(JOB, skill="made-up-skill"),
    ],
)
def test_a_job_asked_for_other_work_since_its_last_good_run_wakes(
    before: ScheduledJob,
) -> None:
    scene = scene_of(SAME)
    last_good(scene, SAVED, job=before)
    assert isinstance(turn(scene), TurnEnd)
    assert checked(scene).payload["result"] == "wake"


def test_only_a_run_that_ended_ok_counts_as_the_last_good_one() -> None:
    scene = scene_of(SAME)
    last_good(scene, SAVED, "failed")
    assert isinstance(turn(scene), TurnEnd)
    assert checked(scene).payload["result"] == "wake"


@pytest.mark.parametrize(
    "broken",
    [
        ToolResult("The page could not be read.", is_error=True, effect="none"),
        # A notice that nothing was fetched is no page, though no error.
        ToolResult(
            "The page redirects to another host: https://example.net/made-up."
            " Nothing was fetched from it.",
            is_error=False,
            effect="none",
        ),
        # A page cut at the size cap may have changed past the cut.
        ToolResult(
            page_text(FEED, "two notes")
            + "\n[The page was longer than 100 bytes. This is its start.]",
            is_error=False,
            effect="none",
        ),
        Failure(kind="unavailable", effect="none", message="Made up.", source="web"),
    ],
)
def test_a_page_that_could_not_be_fetched_is_unclear_and_the_job_runs(
    broken: ToolResult | Failure,
) -> None:
    scene = scene_of({FEED: broken, NEWS: "no news"})
    last_good(scene, SAVED)
    assert isinstance(turn(scene), TurnEnd)
    found = checked(scene)
    assert (found.payload["result"], found.payload["evidence"]) == (
        "unclear",
        f"{FEED} could not be fetched.",
    )
    assert found.payload["pages"] == [
        {"url": FEED, "hash": None},
        {"url": NEWS, "hash": hashed(NEWS, "no news")},
    ]


def test_pages_that_take_longer_than_30_seconds_are_unclear() -> None:
    # Each page takes 20 seconds, so the second is cut off.
    scene = scene_of(SAME, seconds=20.0)
    last_good(scene, SAVED)
    assert isinstance(turn(scene), TurnEnd)
    found = checked(scene)
    assert (found.payload["result"], found.payload["evidence"]) == (
        "unclear",
        "The pages took longer than 30 seconds to fetch.",
    )
    assert found.payload["pages"] == [
        {"url": FEED, "hash": hashed(FEED, "two notes")},
        {"url": NEWS, "hash": None},
    ]


def test_a_stop_cuts_the_fetches_short_and_is_unclear() -> None:
    scene = scene_of({FEED: AsksStop(), NEWS: "no news"})
    last_good(scene, SAVED)
    # The job's run starts, and the stop that was saved ends it.
    assert isinstance(turn(scene), TurnEnd)
    found = checked(scene)
    assert (found.payload["result"], found.payload["evidence"]) == (
        "unclear",
        "A stop cut the page fetches short.",
    )
    assert found.payload["pages"] == [
        {"url": FEED, "hash": None},
        {"url": NEWS, "hash": None},
    ]
    assert scene.fetched == [FEED]


def test_a_stop_already_asked_for_fetches_nothing_and_is_unclear() -> None:
    scene = scene_of(SAME)
    deps = dataclasses.replace(scene.loop.deps, jobs=scene.jobs)
    deps.running.ask_stop(SESSION)
    found = asyncio.run(check_pages(SESSION, PAGES, "notes", 1.0, deps))
    assert isinstance(found, PageCheck)
    assert found.answer == WakeAnswer("unclear", "A stop cut the page fetches short.")
    assert found.pages == ((FEED, None), (NEWS, None))
    assert scene.fetched == []


def test_evidence_naming_a_long_address_is_cut_to_one_short_line() -> None:
    long = "https://example.com/" + "made-up/" * 240
    scene = scene_of({long: "big news"})
    last_good(scene, [{"url": long, "hash": hashed(long, "no news")}])
    deps = dataclasses.replace(scene.loop.deps, jobs=scene.jobs)
    pages = WakePages((long,), told_text(JOB), JOB.skill)
    found = asyncio.run(check_pages(SESSION, pages, "notes", 1.0, deps))
    assert isinstance(found, PageCheck)
    evidence = found.answer.evidence
    assert len(evidence) == MOST_WAKE_EVIDENCE_CHARS
    assert evidence == f"{long} has changed."[: MOST_WAKE_EVIDENCE_CHARS - 6] + " (cut)"


def test_a_ledger_that_fails_saves_nothing_and_is_returned() -> None:
    scene = scene_of(SAME)
    gone = Failure(kind="unavailable", effect="none", message="Gone.", source="jobs")
    scene.jobs.fail_next = gone
    assert turn(scene) == gone
    assert kinds(scene) == []


def test_pages_with_no_job_ledger_to_read_are_a_bug() -> None:
    scene = scene_of(SAME)
    with pytest.raises(ValueError, match="no job ledger"):
        asyncio.run(run_turn(SESSION, WAKING, scene.loop.deps))
