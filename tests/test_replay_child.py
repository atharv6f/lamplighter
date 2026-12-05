"""The replay's child: each kind of kill lands where it says, and a new child finishes.

The children run as real processes on a made-up model, so each kill is a
real `SIGKILL` of a process with its store and its world's journal open.
"""

import asyncio
import json
import signal
import subprocess
import sys
from pathlib import Path

import pytest

from lamplighter.adapters import ScriptedBreak, SystemClock
from lamplighter.app.code_revision import REPO_ROOT
from lamplighter.app.config import load_config
from lamplighter.ports import Failure, ModelRequest, canonical_json, inbound_event_id
from tests.crash.child import Reporter
from tests.fake_clock import FakeClock
from tests.invariants import (
    Seen,
    actions_once,
    log_whole,
    outward_asked,
    questions_close,
    runs_end_once,
    saves_once,
)
from tests.kill_kit import calls_wrong
from tests.live.replay_child import (
    REQUESTS,
    SESSION,
    SETTINGS,
    Brain,
    Kill,
    carry_on,
    kill_of,
)
from tests.live.replay_world import JournaledTools, journal_lines, read_world
from tests.model_by_request import ModelByRequest
from tests.replay_scripted_child import CALLS
from tests.store_reading import read_saved

# Every change the requests make, once each, in order, as the made-up
# model's script calls them. A note changes nothing in the world.
CHANGES = [
    (tool, canonical_json(arguments))
    for calls in CALLS
    for tool, arguments in calls
    if tool != "note"
]
# The world after the script, each change made once.
TEXTS = {a["name"]: a["text"] for calls in CALLS for t, a in calls if t == "put"}
LAUNCHED = [a["what"] for calls in CALLS for t, a in calls if t == "launch"]
POSTED = [(a["to"], a["text"]) for calls in CALLS for t, a in calls if t == "post"]
# The line of a child that carried the session on to the end.
IDLE = {"op": "idle", "ends": ["done"] * len(REQUESTS)}


def _child(folder: Path, kill: str) -> tuple[int, list[dict[str, object]]]:
    # The child's exit status, and the report's lines it wrote.
    report = folder / "report.jsonl"
    before = len(_lines(report))
    ran = subprocess.run(
        [
            sys.executable,
            "-m",
            "tests.replay_scripted_child",
            str(folder),
            str(report),
            kill,
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        timeout=120,
    )
    return ran.returncode, _lines(report)[before:]


def _lines(report: Path) -> list[dict[str, object]]:
    if not report.exists():
        return []
    return [json.loads(line) for line in report.read_text().splitlines()]


def _broken(folder: Path) -> list[str]:
    saved = read_saved(folder / "store")
    changes = tuple((c.tool, c.arguments) for c in journal_lines(folder))
    return [
        *actions_once(saved, Seen(changes=changes)),
        # The journal keeps no tool's start, so only the results are checked.
        *calls_wrong(saved.every_event(), ()),
        *runs_end_once(saved),
        *log_whole(saved),
        *saves_once(saved),
        *outward_asked(saved),
        *questions_close(saved),
    ]


@pytest.mark.parametrize(
    "kill", ["stream:1", "stream:7", "model_response", "tool", "tool_result"]
)
def test_a_child_dies_where_its_kill_says_and_the_next_finishes(
    tmp_path: Path, kill: str
) -> None:
    status, said = _child(tmp_path, kill)
    assert status == -signal.SIGKILL
    killed = kill_of(kill)
    assert said == [{"op": "killed", "kind": killed.kind, "pieces": killed.pieces}]
    assert _child(tmp_path, "none") == (0, [IDLE])
    assert [(c.tool, c.arguments) for c in journal_lines(tmp_path)] == CHANGES
    assert _broken(tmp_path) == []


def _saved_of(folder: Path, kind: str) -> int:
    events = read_saved(folder / "store").events[SESSION]
    return sum(1 for e in events if e.type == kind)


@pytest.mark.parametrize(("kill", "replies"), [("stream:3", 0), ("stream:4", 1)])
def test_a_stream_kill_lands_as_its_piece_comes(
    tmp_path: Path, kill: str, replies: int
) -> None:
    # The first reply is three pieces: its call, its usage and its stop.
    # Dying as the third comes saves no reply, and as the fourth, one.
    assert _child(tmp_path, kill)[0] == -signal.SIGKILL
    assert _saved_of(tmp_path, "model_response") == replies


@pytest.mark.parametrize("kind", ["model_response", "tool_result"])
def test_a_save_kill_lands_once_the_first_save_of_its_kind_returned(
    tmp_path: Path, kind: str
) -> None:
    assert _child(tmp_path, kind)[0] == -signal.SIGKILL
    assert _saved_of(tmp_path, kind) == 1


def test_kills_after_each_change_in_turn_make_no_change_twice(tmp_path: Path) -> None:
    # Each child dies at the first change it makes, so four children in a
    # row die after the first four changes, the launch among them.
    for done in range(1, 5):
        assert _child(tmp_path, "tool")[0] == -signal.SIGKILL
        assert len(journal_lines(tmp_path)) == done
    assert _child(tmp_path, "none") == (0, [IDLE])
    assert [(c.tool, c.arguments) for c in journal_lines(tmp_path)] == CHANGES
    assert read_world(tmp_path).launched == LAUNCHED
    assert _broken(tmp_path) == []


def test_a_result_kill_after_a_tool_kill_lands_after_a_tools_own_result(
    tmp_path: Path,
) -> None:
    # The tool kill, at the first put, leaves that call with no result,
    # which the next process answers first. That answer is the harness's,
    # so it does not kill: the next tool's own result does.
    assert _child(tmp_path, "tool")[0] == -signal.SIGKILL
    assert _child(tmp_path, "tool_result")[0] == -signal.SIGKILL
    results = [
        e.payload
        for e in read_saved(tmp_path / "store").events[SESSION]
        if e.type == "tool_result"
    ]
    assert [r.get("harness") for r in results] == [None, "interrupted", None]


def test_a_stream_kill_past_every_piece_never_lands(tmp_path: Path) -> None:
    assert _child(tmp_path, "stream:100000") == (0, [IDLE])
    assert len(journal_lines(tmp_path)) == len(CHANGES)


def test_a_child_says_how_each_run_ended(tmp_path: Path) -> None:
    # A model that fails each request, as the trial's own model says it is,
    # ends each run another way than done, which the session's rule for the
    # calm child must see.
    def refused(_request: ModelRequest) -> ScriptedBreak:
        return ScriptedBreak((), Failure("fatal", "none", "Made up.", "model"))

    config = load_config(SETTINGS)
    models = {
        entry.name: ModelByRequest(refused, profile=entry.profile)
        for entry in config.models
    }
    assert [models[entry.name].profile for entry in config.models] == [
        entry.profile for entry in config.models
    ]
    report = tmp_path / "report.jsonl"
    brain = Brain(config, models)
    none = kill_of("none")
    asyncio.run(carry_on(tmp_path, none, Reporter(report), brain, SystemClock()))
    assert _lines(report) == [{"op": "idle", "ends": ["failed"] * len(REQUESTS)}]


def test_a_kill_is_read_from_its_name() -> None:
    assert kill_of("stream:3") == Kill("stream", 3)
    assert kill_of("tool_result") == Kill("tool_result")
    assert kill_of("none") == Kill("none")
    for wrong in ("stream:0", "stream:x", "tool_intent", ""):
        with pytest.raises(ValueError):
            kill_of(wrong)


def test_each_request_is_saved_once_the_run_before_it_ended(tmp_path: Path) -> None:
    _child(tmp_path, "none")
    events = read_saved(tmp_path / "store").events[SESSION]
    starts = [e.cause for e in events if e.type == "run_started"]
    assert starts == [inbound_event_id("terminal", n) for n, _ in REQUESTS]


def test_each_request_asks_for_the_calls_the_made_up_model_makes() -> None:
    # The made-up model's script stands for a model that does what each
    # request says, so each call's tool and values are in its words.
    assert len(CALLS) == len(REQUESTS)
    for (_, text), calls in zip(REQUESTS, CALLS, strict=True):
        for tool, arguments in calls:
            assert f"use {tool} to" in text.lower()
            assert all(str(value) in text for value in arguments.values())


def test_the_world_is_read_back_from_its_journal(tmp_path: Path) -> None:
    assert read_world(tmp_path).changed == []
    _child(tmp_path, "none")
    world = read_world(tmp_path)
    assert world.texts == TEXTS
    assert world.launched == LAUNCHED
    assert world.posted == POSTED
    assert world.changed == CHANGES


def test_only_the_four_tools_are_offered(tmp_path: Path) -> None:
    tools = JournaledTools(tmp_path, FakeClock(), lambda: None)
    names = [entry.spec.name for entry in tools.list_tools()]
    assert names == ["launch", "note", "post", "put"]
