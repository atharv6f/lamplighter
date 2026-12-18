"""The parts of the kills measurement that need no service and no model."""

import ast
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from typing import cast

import pytest

from lamplighter.adapters.owner_socket_server import SOCKET_FILE
from lamplighter.app.config import load_config
from lamplighter.app.safe_mode import STARTS_FILE
from lamplighter.core import Reply
from lamplighter.core.event_types import (
    APPROVAL_ASKED,
    MODEL_RESPONSE,
    REPLY_READY,
    SESSION_STARTED,
    TOOL_INTENT,
    TOOL_RESULT,
    WORKSPACE_SAVED,
)
from lamplighter.ports import (
    RUN_END,
    RUN_STARTED,
    Event,
    JsonObject,
    Message,
    StopEvent,
    TextPart,
    ToolCallPart,
    to_plain,
    workspace_notice_out_id,
)
from scripts.measure import coding_kills
from scripts.measure.coding_kills import (
    DATA_FILES,
    EXPORT,
    KILLED,
    LEFT,
    PASSED,
    POINTS,
    Left,
    Point,
    Service,
    Sessions,
    a_save_due,
    being_made,
    carried_to_review,
    ended,
    exported,
    joined_kills,
    judged_kills,
    kills_while,
    local_only,
    open_calls,
    question,
    results_twice,
    reviewer_working,
    reviewers,
    reviewers_per_call,
    roots,
    roots_running,
    runs_ended,
    runs_replied_twice,
    save_due,
    saved_more_than_once,
    shop_files,
    socket_file,
    stopped,
    turned_away,
)
from scripts.measure.own_settings import Own, own_settings


def event(
    seq: int,
    kind: str,
    payload: JsonObject,
    run: str | None = "run-1",
    session: str = "made-up-session",
) -> Event:
    """Make one made-up event of a session."""
    return Event(
        session_id=session,
        seq=seq,
        pos=seq,
        event_id=f"made-up-{session}-{seq}",
        type=kind,
        v=1,
        payload=payload,
        at="2026-01-01T00:00:00.000000Z",
        run_id=run,
        step=None,
        duration_ms=None,
        cause=None,
    )


def child_of(kind: str, parent: str = "code", intent_seq: int = 3) -> Event:
    """Make the first event of a sub-run's child of `kind`, from a call of `parent`."""
    origin: JsonObject = {
        "session_id": parent,
        "run_id": "run-1",
        "intent_seq": intent_seq,
        "kind": kind,
        "depth": 1,
    }
    return event(1, SESSION_STARTED, {"parent": origin})


ROOT = event(1, SESSION_STARTED, {"parent": None})
RAN = (event(2, RUN_STARTED, {}), event(3, RUN_END, {}))


def test_roots_and_reviewers_are_told_by_the_first_event() -> None:
    found = {
        "code": (ROOT,),
        "reviewer": (child_of("review"),),
        "explorer": (child_of("explore"),),
        "review": (ROOT,),
    }
    assert roots(found) == ["code", "review"]
    assert reviewers(found) == ["reviewer"]
    assert roots({"empty": ()}) == ["empty"]


def test_reviewers_are_counted_for_each_call() -> None:
    found = {
        "first": (child_of("review", "code", 3),),
        "second": (child_of("review", "code", 9),),
        "explorer": (child_of("explore", "code", 3),),
    }
    assert reviewers_per_call(found) == {"code:3": 1, "code:9": 1}
    again = {**found, "again": (child_of("review", "code", 3),)}
    assert reviewers_per_call(again) == {"code:3": 2, "code:9": 1}


def intent(seq: int, name: str, call: str = "call-1") -> Event:
    """Make a tool call's intent."""
    return event(seq, TOOL_INTENT, {"name": name, "call_id": call})


def result(seq: int, call: str = "call-1") -> Event:
    """Make a tool call's result."""
    return event(seq, TOOL_RESULT, {"call_id": call})


def reply(seq: int, *calls: tuple[str, str]) -> Event:
    """Make a saved reply asking for each (id, tool) call, or saying a word."""
    parts = tuple(ToolCallPart(call, name, {}) for call, name in calls)
    end = StopEvent("tool_calls", "tool_use", None, 0)
    message = Message("assistant", parts or (TextPart("Done."),))
    payload = cast(JsonObject, to_plain(Reply(message, None, end)))
    return event(seq, MODEL_RESPONSE, payload)


def test_a_reviewer_works_while_its_parent_s_call_has_no_result() -> None:
    asked = (ROOT, reply(2, ("call-1", "review_change")), intent(3, "review_change"))
    assert open_calls(asked, "review_change") == {"call-1"}
    assert open_calls(asked, "run_tests") == set()
    working = {"code": asked, "reviewer": (child_of("review"),)}
    assert reviewer_working(working)
    assert not reviewer_working({**working, "code": (*asked, result(4))})
    assert not reviewer_working({"code": asked})
    # An explorer is no reviewer, and a reviewer of a missing parent works for none.
    assert not reviewer_working({"code": asked, "x": (child_of("explore"),)})
    assert not reviewer_working({"reviewer": (child_of("review", "gone"),)})


def test_only_the_last_reply_s_calls_are_open() -> None:
    # A call id is one of a kind only within its reply: an old open id of an
    # earlier reply is not this reply's.
    earlier = (reply(1, ("call-1", "review_change")), intent(2, "review_change"))
    later = (reply(3, ("call-1", "review_change")), intent(4, "review_change"))
    assert open_calls((*earlier, *later, result(5)), "review_change") == set()
    assert open_calls((*earlier, result(3), *later), "review_change") == {"call-1"}


def test_the_work_ended_only_with_enough_sessions_whose_runs_all_ended() -> None:
    code = (ROOT, *RAN)
    assert ended({"code": code}, 1)
    assert not ended({"code": code}, 2)
    assert ended({"code": code, "review": code}, 2)
    assert not ended({}, 1)
    working = (child_of("explore"), event(2, RUN_STARTED, {}))
    assert not ended({"code": code, "explorer": working}, 1)
    assert not runs_ended([])
    assert not runs_ended([event(1, RUN_STARTED, {})])


def test_roots_running_counts_roots_whose_run_started() -> None:
    preparing = {"code": (ROOT, *RAN), "review": (ROOT,)}
    assert roots_running(preparing) == 1
    assert roots_running({**preparing, "review": (ROOT, RAN[0])}) == 2
    assert roots_running({"code": (ROOT, *RAN), "x": (child_of("review"), *RAN)}) == 1


def test_a_save_is_due_after_a_reply_calling_the_tests_and_before_its_save() -> None:
    asks = reply(1, ("call-1", "run_tests"))
    assert save_due([asks])
    assert not save_due([asks, event(2, WORKSPACE_SAVED, {})])
    assert not save_due([asks, intent(2, "run_tests")])
    assert not save_due([reply(1)])
    assert not save_due([])


def test_a_save_is_due_before_a_review_too() -> None:
    asks = reply(1, ("call-1", "review_change"))
    assert save_due([asks])
    assert not save_due([asks, event(2, WORKSPACE_SAVED, {})])
    assert not save_due([reply(1, ("call-1", "write_file"))])


def test_only_a_root_session_is_due_a_save() -> None:
    asks = reply(2, ("call-1", "run_tests"))
    assert a_save_due({"code": (ROOT, asks)})
    # A child has no copy: a call it names is never saved for.
    assert not a_save_due({"child": (child_of("review"), asks)})


def test_a_saving_call_answered_with_no_intent_has_no_save_due() -> None:
    # As a call with bad arguments is answered, never run.
    asks = reply(1, ("call-1", "review_change"))
    assert not save_due([asks, result(2, "call-1")])


def test_a_save_waits_for_the_calls_before_it_in_the_reply() -> None:
    asks = reply(1, ("call-1", "write_file"), ("call-2", "run_tests"))
    writing = [asks, intent(2, "write_file")]
    assert not save_due(writing)
    written = [*writing, result(3)]
    assert save_due(written)
    assert not save_due([*written, event(4, WORKSPACE_SAVED, {})])
    assert not save_due([*written, intent(4, "run_tests", "call-2")])
    # A save for an earlier call of the reply is not this one's.
    first = reply(1, ("call-1", "review_change"), ("call-2", "run_tests"))
    saved = [first, event(2, WORKSPACE_SAVED, {}), intent(3, "review_change")]
    assert not save_due(saved)
    assert save_due([*saved, result(4)])


def test_a_copy_is_being_made_while_it_has_a_folder_and_no_record(
    tmp_path: Path,
) -> None:
    assert not being_made(tmp_path, set())
    (tmp_path / "copies" / "w1").mkdir(parents=True)
    assert being_made(tmp_path, set())
    assert not being_made(tmp_path, {"w1"})
    (tmp_path / "records").mkdir()
    (tmp_path / "records" / "w1.json").write_text("{}")
    assert not being_made(tmp_path, set())


def test_an_exported_tree_is_seen_once_it_holds_a_file(tmp_path: Path) -> None:
    tree = tmp_path / "checks" / "made-up" / "tree"
    assert not exported(tmp_path)
    tree.mkdir(parents=True)
    (tmp_path / "walls").mkdir()
    (tmp_path / "walls" / "made-up").touch()
    assert not exported(tmp_path)
    (tree / "shop.py").write_text("")
    assert exported(tmp_path)


def test_a_cache_fill_s_export_is_not_a_tests_run(tmp_path: Path) -> None:
    # A fill exports into checks too, but outside a wall, with no marker.
    tree = tmp_path / "checks" / "fill-shop" / "tree"
    tree.mkdir(parents=True)
    (tree / "shop.py").write_text("")
    assert not exported(tmp_path)


def test_a_question_is_found_by_its_summary() -> None:
    asked = event(2, APPROVAL_ASKED, {"summary": "Run a made-up command"})
    assert question({"code": (ROOT, *RAN)}) is None
    assert question({"code": (ROOT, asked)}) == "Run a made-up command"


def test_a_session_turned_away_is_found_by_its_notice(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    told = {"review": ["made-up-other", workspace_notice_out_id("review")]}

    def rows(store: Path, session: str) -> list[SimpleNamespace]:
        return [SimpleNamespace(out_id=out) for out in told.get(session, [])]

    monkeypatch.setattr(coding_kills, "outbox_rows", rows)
    found = {"code": (ROOT, *RAN), "review": (ROOT,)}
    assert turned_away(Path("/made/up"), found) == "review"
    assert turned_away(Path("/made/up"), {"code": (ROOT, *RAN)}) is None
    # A session with a run is not read for it.
    told["code"] = [workspace_notice_out_id("code")]
    assert turned_away(Path("/made/up"), {"code": (ROOT, *RAN)}) is None
    assert turned_away(Path("/made/up"), {"code": (ROOT,)}) == "code"


def test_a_stop_that_fails_is_told_not_raised(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refused(process: subprocess.Popen[bytes]) -> int:
        raise SystemExit("The service did not stop in 60 seconds.")

    monkeypatch.setattr(coding_kills, "stop_service", refused)
    service = Service(own_in(tmp_path), sleeper())
    try:
        assert "did not stop" in stopped(service)
    finally:
        service.process.kill()
        service.process.wait()

    def stops(process: subprocess.Popen[bytes]) -> int:
        return 0

    monkeypatch.setattr(coding_kills, "stop_service", stops)
    assert stopped(service) == "with 0"


def test_a_call_saved_twice_after_its_reply_or_result_is_found() -> None:
    once = [
        reply(1, ("call-1", "run_tests")),
        event(2, WORKSPACE_SAVED, {}),
        intent(3, "run_tests"),
        reply(4, ("call-2", "review_change")),
        event(5, WORKSPACE_SAVED, {}),
        intent(6, "review_change", "call-2"),
    ]
    assert saved_more_than_once(once) == []
    twice = [*once[:2], event(3, WORKSPACE_SAVED, {}), intent(4, "run_tests")]
    assert saved_more_than_once(twice) == ["made-up-session:4"]
    # Another tool's call is not one that saves first.
    other = [*once[:2], event(3, WORKSPACE_SAVED, {}), intent(4, "shell")]
    assert saved_more_than_once(other) == []


def test_two_saving_calls_of_one_reply_are_saved_once_each() -> None:
    both = [
        reply(1, ("call-1", "run_tests"), ("call-2", "review_change")),
        event(2, WORKSPACE_SAVED, {}),
        intent(3, "run_tests"),
        result(4),
        event(5, WORKSPACE_SAVED, {}),
        intent(6, "review_change", "call-2"),
    ]
    assert saved_more_than_once(both) == []
    again = [*both[:5], event(6, WORKSPACE_SAVED, {}), intent(7, "review_change")]
    assert saved_more_than_once(again) == ["made-up-session:7"]


def test_a_call_with_two_results_and_a_run_with_two_replies_are_found() -> None:
    assert results_twice([result(1), result(2, "call-2")]) == []
    assert results_twice([result(1), result(2)]) == ["made-up-session:2"]
    # The same id in a later reply is another call.
    assert results_twice([result(1), reply(2, ("call-1", "shell")), result(3)]) == []
    one = [event(1, REPLY_READY, {}, "run-1"), event(2, REPLY_READY, {}, "run-2")]
    assert runs_replied_twice(one) == []
    assert runs_replied_twice([*one, event(3, REPLY_READY, {}, "run-1")]) == ["run-1"]


def test_a_socket_file_is_told_from_the_one_before(tmp_path: Path) -> None:
    socket = tmp_path / SOCKET_FILE
    assert socket_file(socket) is None
    socket.touch()
    old = socket_file(socket)
    assert old is not None and socket_file(socket) == old
    socket.unlink()
    socket.touch()
    os.utime(socket, ns=(old[1] + 1_000, old[1] + 1_000))
    assert socket_file(socket) not in (None, old)


def own_in(root: Path) -> Own:
    """Make the folders a measurement names, all in `root`."""
    (root / "store").mkdir()
    return Own(root, root / "settings.toml", root / "store", root / "work")


def sleeper() -> subprocess.Popen[bytes]:
    """Start a process that waits, standing in for the service."""
    return subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])


def test_a_point_the_work_passed_is_not_killed(tmp_path: Path) -> None:
    service = Service(own_in(tmp_path), sleeper())
    try:
        point = Point("made-up point", lambda _: False, lambda _: False)
        assert kills_while(service, [point], lambda _: True) == ({}, [point])
        assert service.process.poll() is None
    finally:
        service.process.kill()
        service.process.wait()


@pytest.mark.parametrize(("inside", "outcome"), [(True, KILLED), (False, LEFT)])
def test_a_seen_point_is_killed_and_the_service_started_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, inside: bool, outcome: str
) -> None:
    own = own_in(tmp_path)
    socket = own.store / SOCKET_FILE
    # The killed service leaves its socket file behind.
    socket.touch()
    old = socket_file(socket)
    started: list[subprocess.Popen[bytes]] = []

    def bind() -> None:
        socket.unlink()
        socket.touch()
        later = time.time_ns() + 1_000_000_000
        os.utime(socket, ns=(later, later))

    def start(given: Own) -> subprocess.Popen[bytes]:
        # The new service binds its socket anew, a moment after it starts.
        threading.Timer(0.3, bind).start()
        started.append(sleeper())
        return started[-1]

    monkeypatch.setattr(coding_kills, "start_service", start)
    first = sleeper()
    service = Service(own, first)
    seen_after: list[int | None] = []

    def still(sessions: Sessions) -> bool:
        seen_after.append(first.poll())
        return inside

    # Earlier starts that would put the new one in safe mode.
    (own.store / STARTS_FILE).write_text("made-up starts\n")

    try:
        point = Point("made-up point", lambda _: True, still)
        went = kills_while(service, [point], lambda _: False)
        assert went == ({"made-up point": outcome}, [])
        # Looked at again only once the old service was gone.
        assert seen_after == [-9]
        assert service.process is started[0]
        assert socket_file(socket) not in (None, old)
        assert (own.store / STARTS_FILE).read_text() == ""
        assert service.process.poll() is None
    finally:
        for process in (first, *started):
            process.kill()
            process.wait()


def test_every_point_is_watched_at_once_and_killed_in_the_order_seen(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    own = own_in(tmp_path)
    socket = own.store / SOCKET_FILE
    socket.touch()
    started: list[subprocess.Popen[bytes]] = []

    def start(given: Own) -> subprocess.Popen[bytes]:
        # Each new service binds a socket file of its own at once.
        socket.unlink()
        socket.touch()
        later = time.time_ns() + (len(started) + 1) * 1_000_000_000
        os.utime(socket, ns=(later, later))
        started.append(sleeper())
        return started[-1]

    monkeypatch.setattr(coding_kills, "start_service", start)
    service = Service(own, sleeper())
    first = service.process
    # The later point comes first; the earlier one only after that kill.
    early = Point("early", lambda _: len(started) == 1, lambda _: True)
    late = Point("late", lambda _: not started, lambda _: True)
    never = Point("never", lambda _: False, lambda _: True)
    try:
        went, unseen = kills_while(
            service, [early, late, never], lambda _: len(started) == 2
        )
        assert list(went.items()) == [("late", KILLED), ("early", KILLED)]
        assert unseen == [never]
    finally:
        for process in (first, *started):
            process.kill()
            process.wait()


def test_only_the_export_is_carried_to_the_review() -> None:
    def point(name: str) -> Point:
        return Point(name, lambda _: False, lambda _: False)

    save, export, child = point("save"), point(EXPORT), point("child")
    assert carried_to_review([save, export, child]) == [export]


def test_a_point_the_chat_missed_may_be_killed_in_the_review() -> None:
    def point(name: str) -> Point:
        return Point(name, lambda _: False, lambda _: False)

    coding = {"create": KILLED}
    review = {"review preparation": KILLED, EXPORT: LEFT}
    unseen = [point("save"), point(EXPORT), point("child")]
    assert joined_kills(coding, review, unseen) == {
        "create": KILLED,
        "review preparation": KILLED,
        EXPORT: LEFT,
        "save": PASSED,
        "child": PASSED,
    }


PRINTS = {"/made/up": "0123456789abcdef"}
GOOD = Left(2, {}, [])
ALL_KILLED: dict[str, str] = dict.fromkeys(POINTS, KILLED)


def sessions() -> dict[str, tuple[Event, ...]]:
    """Make the sessions of a good run: two roots, a reviewer and an explorer."""
    return {
        "code": (ROOT, *RAN),
        "reviewer": (child_of("review"), *RAN),
        "explorer": (child_of("explore"), *RAN),
        "review": (ROOT, *RAN),
    }


def held(
    kills: dict[str, str] = ALL_KILLED,
    found: dict[str, tuple[Event, ...]] | None = None,
    left: Left = GOOD,
    after: dict[str, str] = PRINTS,
) -> bool:
    """Judge a good run with some of its parts changed."""
    found = sessions() if found is None else found
    return judged_kills(kills, found, left, PRINTS, after)[1]


def test_a_good_run_holds() -> None:
    assert held()


def test_each_point_must_be_killed_inside_its_step() -> None:
    assert not held(kills={**ALL_KILLED, "save": PASSED})
    assert not held(kills={**ALL_KILLED, "create": LEFT})
    assert not held(kills={k: v for k, v in ALL_KILLED.items() if k != "child"})


def test_each_part_of_what_was_left_is_needed() -> None:
    assert not held(left=Left(3, {}, []))
    assert not held(left=Left(2, {123: "/bin/sleep 900"}, []))
    assert not held(left=Left(2, {}, ["checks/t1"]))
    assert not held(after={"/made/up": "fedcba9876543210"})


def test_each_part_of_the_sessions_is_needed() -> None:
    unended = sessions()
    unended["explorer"] = (child_of("explore"), RAN[0])
    assert not held(found=unended)
    one_root = {k: v for k, v in sessions().items() if k != "review"}
    assert not held(found=one_root, left=Left(1, {}, []))
    two_reviewers = {**sessions(), "second": sessions()["reviewer"]}
    assert not held(found=two_reviewers)
    two_calls = {**sessions(), "second": (child_of("review", "code", 9), *RAN)}
    assert held(found=two_calls)
    no_reviewer = {k: v for k, v in sessions().items() if k != "reviewer"}
    assert not held(found=no_reviewer)
    saved = sessions()
    saved["code"] = (
        ROOT,
        reply(2, ("call-1", "run_tests")),
        event(3, WORKSPACE_SAVED, {}),
        event(4, WORKSPACE_SAVED, {}),
        intent(5, "run_tests"),
    )
    assert not held(found=saved)
    resulted = sessions()
    resulted["code"] = (*resulted["code"], result(4), result(5))
    assert not held(found=resulted)
    resulted["code"] = (*sessions()["code"], result(4), reply(5), result(6))
    assert held(found=resulted)
    replied = sessions()
    replied["review"] = (
        *replied["review"],
        event(4, REPLY_READY, {}),
        event(5, REPLY_READY, {}),
    )
    assert not held(found=replied)


def test_the_shop_s_test_leaves_a_process_naming_the_folder(tmp_path: Path) -> None:
    root = tmp_path / "made-up-root"
    files = shop_files(root)
    assert sum(name.startswith("data/") for name in files) == DATA_FILES
    for name, text in files.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(text)
    # The test runs with its wait and its process caught, so it is quick.
    run = (
        "import subprocess, time, unittest\n"
        "started = []\n"
        "time.sleep = lambda seconds: started.append(seconds)\n"
        "subprocess.Popen = lambda *a, **k: started.append((a, k))\n"
        "argv = ['t', 'discover', '-s', 'tests']\n"
        "unittest.main(module=None, argv=argv, exit=False)\n"
        "print(repr(started))\n"
    )
    done = subprocess.run(
        [sys.executable, "-B", "-c", run],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
        check=True,
    )
    assert "OK" in done.stderr, done.stderr
    started = ast.literal_eval(done.stdout.strip().splitlines()[-1])
    (argv,), options = started[0]
    assert argv[-1] == str(root)
    assert options["start_new_session"] is True
    assert started[1] == 20


def test_the_kills_settings_load_with_every_route_on_the_local_model(
    tmp_path: Path,
) -> None:
    own = own_settings(tmp_path)
    own.settings.write_text(local_only(own.settings.read_text()))
    config = load_config(own.settings)
    assert [model.name for model in config.models] == [coding_kills.LOCAL]
    assert all(route.models == (coding_kills.LOCAL,) for route in config.routes)


@pytest.mark.parametrize(
    ("models", "said"),
    [
        ('[[models]]\nname = "local"\n', "one frontier model table"),
        ('[[models]]\nname = "frontier"\n' * 2, "one frontier model table"),
        ('[[models]]\nname = "frontier"\n', "no model table after"),
    ],
)
def test_settings_of_another_shape_stop_the_kills(models: str, said: str) -> None:
    with pytest.raises(SystemExit, match=said):
        local_only('models = ["frontier"]\n' + models)
