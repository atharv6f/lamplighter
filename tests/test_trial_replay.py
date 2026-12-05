"""The `replay` session: its plan, its children in turn, its rule and its counts.

The children run as real processes on a made-up model, as
`tests/test_replay_child.py` runs them, so the session is played offline
from its plan to its verdict.
"""

import dataclasses
import json
import signal
import subprocess
from pathlib import Path
from typing import Any

import pytest

import scripts.trial.__main__ as trial
from lamplighter.app.code_revision import REPO_ROOT
from lamplighter.app.config import Config, load_config
from lamplighter.ports import Event, Failure, ToolCallPart, event_id_for
from scripts.trial.replay_plan import CALM, KILLS, KINDS, ReplayPlan, draw_replay
from scripts.trial.sessions.replay import (
    ChildRan,
    Played,
    RunChild,
    child_runner,
    died,
    idle,
    play_replay,
)
from scripts.trial.sessions.replay_judged import (
    Recall,
    children_line,
    children_wrong,
    recalls,
    recalls_line,
    recalls_wrong,
    store_wrong,
)
from tests.live.replay_child import REQUESTS, SESSION, SETTINGS, kill_of
from tests.live.replay_world import journal_lines
from tests.replay_scripted_child import CALLS
from tests.run_history import AT, reply_payload
from tests.store_reading import Saved, read_saved

SCRIPTED = "tests.replay_scripted_child"
# The changes the made-up model's script makes, each once: a note changes
# nothing in the world.
CHANGES = sum(1 for calls in CALLS for tool, _ in calls if tool != "note")
KILLED = -signal.SIGKILL
DONE = {"op": "idle", "ends": ["done"] * len(REQUESTS)}


def _killed(kill: str) -> ChildRan:
    parsed = kill_of(kill)
    said = {"op": "killed", "kind": parsed.kind, "pieces": parsed.pieces}
    return ChildRan(kill, KILLED, (said,))


def _idle(kill: str, ends: list[str] | None = None) -> ChildRan:
    said = DONE if ends is None else {"op": "idle", "ends": ends}
    return ChildRan(kill, 0, (said,))


def test_a_plan_draws_ten_kills_each_a_child_reads() -> None:
    plan = draw_replay(4817)
    assert plan == draw_replay(4817)
    assert len(plan.kills) == KILLS == 10
    for kill in plan.kills:
        parsed = kill_of(kill)
        assert parsed.kind in KINDS
        assert (1 <= parsed.pieces <= 20) if parsed.kind == "stream" else True


def test_plans_draw_every_kind_and_the_whole_range_of_pieces() -> None:
    kills = [kill_of(k) for seed in range(200) for k in draw_replay(seed).kills]
    assert {k.kind for k in kills} == set(KINDS)
    pieces = {k.pieces for k in kills if k.kind == "stream"}
    assert min(pieces) == 1
    assert max(pieces) == 20
    assert draw_replay(1).kills != draw_replay(2).kills


def test_a_child_died_only_with_its_line_and_sigkill() -> None:
    assert died(_killed("tool"))
    assert not died(ChildRan("tool", KILLED, ()))
    assert not died(ChildRan("tool", 1, _killed("tool").said))
    assert idle(_idle(CALM))
    assert not idle(ChildRan(CALM, 1, (DONE,)))
    assert not idle(ChildRan(CALM, 0, ()))
    assert not died(_idle(CALM))


def test_children_run_in_turn_then_a_calm_one() -> None:
    plan = ReplayPlan(1, ("tool", "stream:3", "model_response"))
    asked: list[str] = []

    def run(kill: str) -> ChildRan:
        asked.append(kill)
        return _idle(kill) if kill == CALM else _killed(kill)

    played = play_replay(run, plan)
    assert asked == ["tool", "stream:3", "model_response", CALM]
    assert [ran.kill for ran in played.children] == asked
    assert children_wrong(played, plan) == []


def test_the_session_stops_at_a_child_that_broke() -> None:
    plan = ReplayPlan(1, ("tool", "stream:3", "model_response"))
    asked: list[str] = []

    def run(kill: str) -> ChildRan:
        asked.append(kill)
        return ChildRan(kill, 1, ()) if kill == "stream:3" else _killed(kill)

    played = play_replay(run, plan)
    assert asked == ["tool", "stream:3"]
    assert children_wrong(played, plan) == [
        "the child for stream:3 ended with status 1",
        "not shown: 1 of the 3 kills landed",
        "the calm child never ran",
    ]


def test_a_calm_child_whose_runs_did_not_all_end_done_fails() -> None:
    plan = ReplayPlan(1, ("tool",))
    failed = Played((_killed("tool"), _idle(CALM, ["done", "failed", "done"])))
    assert children_wrong(failed, plan) == [
        "not every run ended done: ['done', 'failed', 'done']"
    ]
    broke = Played((_killed("tool"), ChildRan(CALM, None, ())))
    assert children_wrong(broke, plan) == ["the child for none ended with status None"]


def test_the_children_line_counts_the_kills_that_landed() -> None:
    plan = ReplayPlan(5, ("tool", "stream:30"))
    played = Played((_killed("tool"), _idle("stream:30"), _idle(CALM)))
    line: Any = children_line(played, plan)
    assert line["seed"] == 5
    assert line["kills"] == ["tool", "stream:30"]
    assert line["landed"] == 1
    assert [r["status"] for r in line["ran"]] == [KILLED, 0, 0]


def test_a_child_runner_runs_the_child_and_reads_its_lines(tmp_path: Path) -> None:
    run = child_runner(SCRIPTED, tmp_path, REPO_ROOT)
    assert run("tool") == _killed("tool")
    assert run(CALM) == _idle(CALM)
    assert run(CALM) == _idle(CALM)


def test_a_child_past_its_time_is_given_no_status(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def too_long(*_args: object, **_kwargs: object) -> object:
        raise subprocess.TimeoutExpired("child", 900.0)

    monkeypatch.setattr(subprocess, "run", too_long)
    assert child_runner(SCRIPTED, tmp_path, REPO_ROOT)("tool") == ChildRan(
        "tool", None, ()
    )


def test_a_whole_replay_on_the_made_up_model_breaks_no_rule(tmp_path: Path) -> None:
    kills = ("tool", "stream:5", "model_response", "tool", "tool_result", "tool")
    plan = ReplayPlan(3, kills)
    played = play_replay(child_runner(SCRIPTED, tmp_path, REPO_ROOT), plan)
    assert [died(ran) for ran in played.children] == [True] * 6 + [False]
    assert children_wrong(played, plan) == []
    saved = read_saved(tmp_path / "store")
    changes = [(c.tool, c.arguments) for c in journal_lines(tmp_path)]
    assert len(changes) == CHANGES
    assert store_wrong(saved, changes) == []
    # The tool kills cut off the shopping put, the meeting put and the
    # launch. The next child's check finds each put in the world, and a
    # launch has nothing to check it by. The made-up model goes on with
    # its script after each, so it never calls the same tool again in that
    # run. The launch was asked about, as the trial's policy asks.
    found = recalls(saved.events[SESSION], saved.effects)
    assert found == [
        Recall("put", "took_effect", False, "none", False),
        Recall("put", "took_effect", False, "none", False),
        Recall("launch", "unknown", True, "none", False),
    ]
    assert recalls_wrong(found) == []


def _replayed(folder: Path) -> tuple[Saved, list[tuple[str, str]]]:
    plan = ReplayPlan(3, ("tool", "tool"))
    play_replay(child_runner(SCRIPTED, folder, REPO_ROOT), plan)
    changes = [(c.tool, c.arguments) for c in journal_lines(folder)]
    return read_saved(folder / "store"), changes


def test_each_rule_of_the_store_is_judged(tmp_path: Path) -> None:
    saved, changes = _replayed(tmp_path)
    assert store_wrong(saved, changes) == []
    # Each change twice in the world, as a harness that ran a call again
    # would leave it.
    assert any(w.startswith("actions_once: ") for w in store_wrong(saved, changes * 2))
    # A request lost from the inbox.
    lost = dataclasses.replace(saved, inbox=saved.inbox[:-1])
    assert [w for w in store_wrong(lost, changes) if "messages_once" in w] == [
        f"messages_once: message replay-{len(REQUESTS)} on terminal is not in the inbox"
    ]
    # A gap in the log, and a run with no config named.
    events = list(saved.events[SESSION])
    started = next(n for n, e in enumerate(events) if e.type == "run_started")
    unnamed = dataclasses.replace(
        events[started], payload={**events[started].payload, "config_id": None}
    )
    broken = [*events[:started], unnamed, *events[started + 1 : -1]]
    gaps = dataclasses.replace(saved, events={SESSION: (*broken[:3], *broken[4:])})
    rules = {w.split(":")[0] for w in store_wrong(gaps, changes)}
    assert {"log_whole", "config_named"} <= rules


def test_a_settled_check_is_written_as_it_was_found(tmp_path: Path) -> None:
    saved, _ = _replayed(tmp_path)
    (first, *_) = recalls(saved.events[SESSION], saved.effects)
    assert first.outcome == "took_effect"
    found_not = tuple(
        dataclasses.replace(
            row,
            resolution=dataclasses.replace(row.resolution, happened=False),
        )
        if row.resolution is not None
        else row
        for row in saved.effects
    )
    (first, *_) = recalls(saved.events[SESSION], found_not)
    assert first.outcome == "no_effect"


# A run of hand-made events: a post cut off by a kill, then the model's
# next calls in the same run and in the next.
POST = {"to": "team", "text": "made-up"}


def _event(seq: int, kind: str, payload: dict[str, Any], run: str = "run-1") -> Event:
    return Event(
        session_id=SESSION,
        seq=seq,
        pos=seq,
        event_id=event_id_for(SESSION, seq),
        type=kind,
        v=1,
        payload=payload,
        at=AT,
        run_id=run,
        step=None,
        duration_ms=None,
        cause=None,
    )


def _reply(*calls: ToolCallPart) -> dict[str, Any]:
    return reply_payload(calls, "tool_calls", None, None, None)


def _cut_then(
    *after: tuple[str, dict[str, Any], str], asked: bool = False
) -> list[Event]:
    intent = {"call_id": "c1", "action_class": "outward", "effect_id": 1}
    if asked:
        intent["approval_id"] = "a0"
    head = [
        _event(1, "model_response", _reply(ToolCallPart("c1", "post", POST))),
        _event(2, "tool_intent", intent),
        _event(3, "tool_result", {"call_id": "c1", "harness": "interrupted"}),
    ]
    return head + [
        _event(n, kind, payload, run) for n, (kind, payload, run) in enumerate(after, 4)
    ]


def test_a_call_again_with_the_same_arguments_is_same() -> None:
    again = ToolCallPart("c2", "post", dict(POST))
    events = _cut_then(
        ("model_response", _reply(again), "run-1"),
        ("tool_intent", {"call_id": "c2", "approval_id": "a1"}, "run-1"),
        asked=True,
    )
    found = recalls(events, ())
    assert found == [Recall("post", "unknown", True, "same", True)]
    assert recalls_wrong(found) == []


def test_a_call_again_unasked_though_the_cut_off_was_is_wrong() -> None:
    again = ToolCallPart("c2", "post", dict(POST))
    events = _cut_then(
        ("model_response", _reply(again), "run-1"),
        ("tool_intent", {"call_id": "c2"}, "run-1"),
        asked=True,
    )
    found = recalls(events, ())
    assert recalls_wrong(found) == [
        "a post called again with the same arguments was not asked about"
    ]
    # Unasked both times is the policy's own choice.
    unasked = _cut_then(
        ("model_response", _reply(again), "run-1"),
        ("tool_intent", {"call_id": "c2"}, "run-1"),
    )
    assert recalls_wrong(recalls(unasked, ())) == []


def test_a_call_again_with_other_arguments_is_other_and_unasked() -> None:
    # A call of another tool comes first, asked about, so only a call of
    # the same tool is read.
    note = ToolCallPart("c3", "note", {"n": 1})
    other = ToolCallPart("c2", "post", {"to": "team", "text": "other"})
    events = _cut_then(
        ("model_response", _reply(note), "run-1"),
        ("tool_intent", {"call_id": "c3", "approval_id": "a3"}, "run-1"),
        ("model_response", _reply(other), "run-1"),
        ("tool_intent", {"call_id": "c2"}, "run-1"),
    )
    assert recalls(events, ()) == [Recall("post", "unknown", False, "other", False)]


def test_a_call_in_a_reply_that_did_not_end_whole_is_not_read() -> None:
    again = ToolCallPart("c2", "post", dict(POST))
    failed = Failure(kind="fatal", effect="none", message="made-up", source="model")
    cut = reply_payload((again,), "tool_calls", None, None, failed)
    events = _cut_then(("model_response", cut, "run-1"))
    assert recalls(events, ()) == [Recall("post", "unknown", False, "none", False)]


def test_a_call_in_the_next_run_is_none() -> None:
    again = ToolCallPart("c2", "post", dict(POST))
    events = _cut_then(("model_response", _reply(again), "run-2"))
    assert recalls(events, ()) == [Recall("post", "unknown", False, "none", False)]


def test_a_cut_off_read_and_an_answered_call_are_not_counted() -> None:
    events = _cut_then()
    read = dataclasses.replace(
        events[1], payload={"call_id": "c1", "action_class": "read"}
    )
    assert recalls([events[0], read, events[2]], ()) == []
    whole = dataclasses.replace(events[2], payload={"call_id": "c1", "text": "Sent."})
    assert recalls([events[0], events[1], whole], ()) == []
    # A result the harness wrote for another reason is not a cut-off call.
    denied = dataclasses.replace(
        events[2], payload={"call_id": "c1", "harness": "denied"}
    )
    assert recalls([events[0], events[1], denied], ()) == []


def test_the_recalls_line_counts_the_unknown_apart_and_holds_no_arguments() -> None:
    found = [
        Recall("post", "unknown", True, "same", True),
        Recall("launch", "unknown", False, "other", False),
        Recall("put", "unknown", False, "none", False),
        Recall("put", "unknown", False, "same", False),
        Recall("put", "took_effect", False, "same", True),
        Recall("put", "no_effect", False, "none", False),
    ]
    line: Any = recalls_line(found)
    counts = ("cut_off", "settled_by_check", "unknown", "same", "other", "none")
    assert {k: line[k] for k in (*counts, "asked")} == {
        "cut_off": 6,
        "settled_by_check": 2,
        "unknown": 4,
        "same": 2,
        "other": 1,
        "none": 1,
        "asked": 1,
    }
    assert line["each"][4] == {
        "tool": "put",
        "outcome": "took_effect",
        "next": "same",
        "asked": True,
    }
    assert "made-up" not in json.dumps(line)


def test_the_session_goes_on_past_a_kill_that_did_not_land() -> None:
    # A child whose kill found the work done ends idle, and the next child
    # still runs, so the count of kills that landed is whole.
    plan = ReplayPlan(1, ("tool", "stream:3", "model_response"))
    asked: list[str] = []

    def run(kill: str) -> ChildRan:
        asked.append(kill)
        return _idle(kill) if kill in ("stream:3", CALM) else _killed(kill)

    played = play_replay(run, plan)
    assert asked == ["tool", "stream:3", "model_response", CALM]
    assert children_wrong(played, plan) == ["not shown: 2 of the 3 kills landed"]


def test_a_kill_that_found_the_requests_done_fails_as_not_shown() -> None:
    plan = ReplayPlan(1, ("tool", "stream:20"))
    played = Played((_killed("tool"), _idle("stream:20"), _idle(CALM)))
    assert children_wrong(played, plan) == ["not shown: 1 of the 2 kills landed"]
    none = Played((_idle("tool"), _idle("stream:20"), _idle(CALM)))
    assert children_wrong(none, plan) == ["not shown: 0 of the 2 kills landed"]


def _report(store: Path) -> list[dict[str, Any]]:
    (report,) = (store / "reports").iterdir()
    assert report.name.startswith("replay-")
    return [json.loads(line) for line in report.read_text().splitlines()]


def _trial_store(monkeypatch: pytest.MonkeyPatch, store: Path) -> None:
    config = load_config(SETTINGS)
    moved = dataclasses.replace(
        config, store=dataclasses.replace(config.store, dir=str(store))
    )

    def moved_config(_path: Path) -> Config:
        return moved

    monkeypatch.setattr(trial, "load_config", moved_config)


def test_the_command_plays_the_seed_and_passes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(trial, "REPLAY_CHILD", SCRIPTED)
    _trial_store(monkeypatch, tmp_path)
    assert trial.main(["replay", "--seed", "4817"]) == 0
    lines = _report(tmp_path)
    children, recalled, verdict = lines
    assert children["kind"] == "children"
    assert children["kills"] == list(draw_replay(4817).kills)
    # With the requests enough to outlast them, every kill lands.
    assert children["landed"] == KILLS
    assert children["ran"][-1] == {"kill": CALM, "status": 0, "said": [DONE]}
    assert recalled["kind"] == "recalls"
    assert verdict == {"passed": True}
    (folder,) = (p for p in tmp_path.iterdir() if p.name.startswith("replay-"))
    assert len(journal_lines(folder)) == CHANGES


def test_the_command_fails_when_no_child_opens_the_store(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(trial, "REPLAY_CHILD", "tests.no_such_child")
    _trial_store(monkeypatch, tmp_path)
    assert trial.main(["replay", "--seed", "4817"]) == 1
    children, verdict = _report(tmp_path)
    assert [r["status"] for r in children["ran"]] == [1]
    assert verdict == {"passed": False}


@pytest.mark.parametrize("judge", ["store_wrong", "recalls_wrong"])
def test_the_command_fails_on_a_rule_of_the_store_or_the_recalls_broken(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    judge: str,
) -> None:
    def broken(*_: object) -> list[str]:
        return ["a made-up rule was broken"]

    monkeypatch.setattr(trial, "REPLAY_CHILD", SCRIPTED)
    monkeypatch.setattr(trial, judge, broken)
    _trial_store(monkeypatch, tmp_path)
    assert trial.main(["replay", "--seed", "4817"]) == 1
    assert "FAIL  a made-up rule was broken" in capsys.readouterr().out
    assert _report(tmp_path)[-1] == {"passed": False}


def test_the_command_fails_on_a_child_that_broke_after_the_store_opened(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The calm child runs whole, then reports as one that broke, as a child
    # whose key was refused at the end would.
    real = trial.child_runner

    def broken_calm(module: str, folder: Path, clone: Path) -> RunChild:
        run = real(module, folder, clone)

        def calm_breaks(kill: str) -> ChildRan:
            ran = run(kill)
            return ChildRan(kill, 1, ()) if kill == CALM else ran

        return calm_breaks

    monkeypatch.setattr(trial, "REPLAY_CHILD", SCRIPTED)
    monkeypatch.setattr(trial, "child_runner", broken_calm)
    _trial_store(monkeypatch, tmp_path)
    assert trial.main(["replay", "--seed", "4817"]) == 1
    assert _report(tmp_path)[-1] == {"passed": False}
