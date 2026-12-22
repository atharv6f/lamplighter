"""Kills the service at five points of coding and review, and starts it again.

    uv run python -m scripts.measure.coding_kills PULL

The service runs on a store and folders of its own, with every route on
the local model, so no paid model is called; the local model's server must
be up, as `scripts/local_model.sh` starts it, and `gh` signed in. `[code]`
names this checkout as `lamplighter`, with its GitHub remote, and a made-up
repository `shop` of some thousands of files, whose test takes 20 seconds
and leaves a process of its own running in a session of its own. One
coding chat on `shop` is asked to add a function and its test, call
`run_tests`, then call `review_change`. Then `lamplighter review lamplighter
PULL` starts a review of a merged pull request of this repository's own
branch. The service is killed with SIGKILL, and started again, at each of
these points:

- create: once the chat's copy folder appears, before its record is written;
- save: once a reply that calls `run_tests` or `review_change` is due its
  save before that call, before the save is written;
- tests on an export: while a tests' exported tree is there, in the chat's
  `run_tests` or, if the chat never ran them, in the review's preparation;
- child: while the reviewer child works, before its parent has the result;
- review preparation: once the review's copy folder appears, before its
  run starts.

Every point of a stage is watched at once, as a model may take the steps
in any order, or leave one out: a local model ran its tests through the
shell, and its reviewer child came while the script still waited for the
save. Each point is looked at again just after its kill. A point the work
passed before it was seen, or had left by the time of the kill, fails the
measurement, which is then run again: the small steps, the create and the
save, may need more than one try. A question stops it, since no one is
here to answer. It may take two hours or more: the review's preparation
runs lamplighter's whole suite on the pull request's head, again after
each kill in it, and the local model's turns are slow.

Rule: every point was killed inside its step, and after the restarts the
runs of every session, children included, ended; two sessions that are no
child, and as many copies; at least one reviewer child, and no
`review_change` call with more than one (a call the harness answers itself,
as when the save holds no change, has none); no saves_first call saved more
than once; no call with more than one result; no run with more than one
reply; no process left that names or works in the measurement's folder or a
tests' scratch; no tests' run, removal or wall file left beside the copies;
this checkout, `~/lamplighter-service` and the made-up repository print the
same before and after.
"""

import os
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from lamplighter.adapters.owner_socket_server import SOCKET_FILE
from lamplighter.adapters.terminal import PROMPT
from lamplighter.app.config import load_config
from lamplighter.app.safe_mode import clear_starts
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
from lamplighter.core.sub_run_kinds import REVIEW
from lamplighter.ports import (
    RUN_END,
    RUN_STARTED,
    Event,
    ToolCallPart,
    from_stored,
    workspace_notice_out_id,
)
from scripts.measure.coding_chat import (
    REPLY_S,
    checkout_print,
    checkout_prints,
    ready,
    store_read,
)
from scripts.measure.coding_job import FILES, scratch_repository, shop_entry
from scripts.measure.coding_leftovers import (
    end_left,
    left_files,
    left_processes,
    run_scratches,
)
from scripts.measure.coding_push import git
from scripts.measure.coding_review import head_problem, pull_facts
from scripts.measure.coding_settings import REPO, checkout_problem, coding_settings
from scripts.measure.job_ending import alive
from scripts.measure.lamplighter_cli import command_line
from scripts.measure.own_service import start_service, stop_service
from scripts.measure.own_settings import Own, replaced_once
from scripts.measure.store_reading import outbox_rows, read_session, session_ids
from scripts.measure.verdict import judged
from tests.pty_terminal import Terminal

SHOP = "shop"
SAVES_FIRST = ("run_tests", "review_change")
# The settings' one route for every session but a private one.
LOCAL_ROUTE = ('models = ["frontier"]', 'models = ["local"]')
# The frontier model's table starts so; the settings refuse a model no
# route names, so it goes with its route.
FRONTIER_TABLE = '[[models]]\nname = "frontier"\n'
LOCAL = "local"
# The wait between looks for a point. The create and the save last about a
# second, so each look reads the store once and the wait is short.
LOOK_S = 0.05
READY_S = 120.0
TASK = (
    "In shop.py, add a function count_items(prices) that gives how many"
    " prices there are, with a docstring, and add tests/test_count.py with"
    " one unittest case for it. Then call run_tests once. Then call"
    " review_change once, and tell me what it found. Do not push anything."
)
# Files enough that the create, the save and the export each take long
# enough for a look to land inside them.
DATA_FILES = 3_000
# The point the chat's tests or the review's preparation may come to.
EXPORT = "tests on an export"
POINTS = (
    "create",
    "save",
    EXPORT,
    "child",
    "review preparation",
)
KILLED = "killed"
PASSED = "passed before it was seen"
LEFT = "left its step before the kill"

type Sessions = Mapping[str, Sequence[Event]]
type Probe = Callable[[Sessions], bool]


@dataclass
class Service:
    """The service started last, which every look checks and the end stops."""

    own: Own
    process: subprocess.Popen[bytes]


@dataclass(frozen=True, slots=True)
class Point:
    """A point to kill at: when the work is at it, and whether it still is."""

    name: str
    seen: Probe
    inside: Probe


def shop_files(root: Path) -> dict[str, str]:
    """Give the made-up repository's files, its test naming `root` in its left process.

    The test starts a process in a session of its own, which outlives the
    test unless the harness ends it, and waits 20 seconds, so the export
    is there long enough to be seen.
    """
    test = (
        '"""The made-up shop\'s tests."""\n\n'
        "import subprocess\nimport sys\nimport time\nimport unittest\n\n"
        "from shop import total\n\n"
        f"LEFT = {str(root)!r}\n\n\n"
        "class TotalTest(unittest.TestCase):\n"
        "    def test_total(self):\n"
        "        subprocess.Popen(\n"
        '            [sys.executable, "-c", "import time; time.sleep(900)", LEFT],\n'
        "            start_new_session=True,\n"
        "            stdin=subprocess.DEVNULL,\n"
        "            stdout=subprocess.DEVNULL,\n"
        "            stderr=subprocess.DEVNULL,\n"
        "        )\n"
        "        time.sleep(20)\n"
        "        self.assertEqual(total([]), 0)\n"
    )
    data = {
        f"data/item-{n:04}.txt": f"A made-up item, number {n}.\n"
        for n in range(DATA_FILES)
    }
    return {**FILES, **data, "tests/test_shop.py": test}


def all_events(store: Path) -> dict[str, tuple[Event, ...]]:
    """Give every session's events, by session id."""
    if not (store / "state.db").is_file():
        return {}
    return {s: read_session(store, s) for s in session_ids(store)}


def parent_of(events: Sequence[Event]) -> dict[str, object] | None:
    """Give the call a child's first event names as its parent's, or None."""
    if not events or events[0].type != SESSION_STARTED:
        return None
    parent = events[0].payload.get("parent")
    return cast(dict[str, object], parent) if isinstance(parent, dict) else None


def roots(sessions: Sessions) -> list[str]:
    """Give the sessions that are no sub-run's child."""
    return [s for s, events in sessions.items() if parent_of(events) is None]


def reviewers(sessions: Sessions) -> list[str]:
    """Give the children started by a `review_change` call."""
    return [
        s
        for s, events in sessions.items()
        if (parent_of(events) or {}).get("kind") == REVIEW
    ]


def reviewers_per_call(sessions: Sessions) -> dict[str, int]:
    """Count the reviewer children of each `review_change` call, by session and seq.

    The model may call the reviewer more than once; a kill must never give
    one call two children.
    """
    counts: dict[str, int] = {}
    for child in reviewers(sessions):
        parent = parent_of(sessions[child]) or {}
        call = f"{parent.get('session_id')}:{parent.get('intent_seq')}"
        counts[call] = counts.get(call, 0) + 1
    return counts


def last_reply_span(events: Sequence[Event]) -> tuple[Event | None, Sequence[Event]]:
    """Give the last reply and the events after it, or None and no events.

    A reply's calls and their results all come before the next reply, and
    a call's id is only one of a kind within its reply.
    """
    replies = [i for i, e in enumerate(events) if e.type == MODEL_RESPONSE]
    if not replies:
        return None, ()
    return events[replies[-1]], events[replies[-1] + 1 :]


def calls_of(reply: Event) -> tuple[ToolCallPart, ...]:
    """Give the tool calls of a saved reply, in the model's order."""
    parts = from_stored(Reply, reply.payload).message.parts
    return tuple(part for part in parts if isinstance(part, ToolCallPart))


def open_calls(events: Sequence[Event], name: str) -> set[str]:
    """Give the ids of the last reply's calls of tool `name` with no result yet."""
    _, after = last_reply_span(events)
    asked = {
        str(e.payload.get("call_id"))
        for e in after
        if e.type == TOOL_INTENT and e.payload.get("name") == name
    }
    answered = {str(e.payload.get("call_id")) for e in after if e.type == TOOL_RESULT}
    return asked - answered


def reviewer_working(sessions: Sessions) -> bool:
    """Say whether a reviewer child is there and its parent's call has no result yet."""
    for child in reviewers(sessions):
        parent = str((parent_of(sessions[child]) or {}).get("session_id"))
        if open_calls(sessions.get(parent, ()), "review_change"):
            return True
    return False


def runs_ended(events: Sequence[Event]) -> bool:
    """Say whether the session has run, and every run it started has ended."""
    started = sum(1 for e in events if e.type == RUN_STARTED)
    return started > 0 and started == sum(1 for e in events if e.type == RUN_END)


def ended(sessions: Sessions, roots_wanted: int) -> bool:
    """Say whether that many sessions are there, and every session's runs ended."""
    return len(roots(sessions)) >= roots_wanted and all(
        runs_ended(events) for events in sessions.values()
    )


def roots_running(sessions: Sessions) -> int:
    """Count the sessions, no child among them, whose first run has started."""
    return sum(any(e.type == RUN_STARTED for e in sessions[s]) for s in roots(sessions))


def save_due(events: Sequence[Event]) -> bool:
    """Say whether a save before one of the last reply's saving calls is under way.

    The reply's calls run one at a time, in its order, and a save comes
    just before each `run_tests` or `review_change` intent. So a save is
    under way once each call before such a call has its result, until its
    save or its intent is written.
    """
    reply, after = last_reply_span(events)
    if reply is None:
        return False
    calls = calls_of(reply)
    results = [i for i, e in enumerate(after) if e.type == TOOL_RESULT]
    answered = {str(after[i].payload.get("call_id")) for i in results}
    intended = {str(e.payload.get("call_id")) for e in after if e.type == TOOL_INTENT}
    since = results[-1] + 1 if results else 0
    saved = any(e.type == WORKSPACE_SAVED for e in after[since:])
    return (
        not saved
        and any(
            call.name in SAVES_FIRST
            # A call answered with no intent, such as one with bad arguments,
            # never had its save.
            and call.id not in intended | answered
            and {earlier.id for earlier in calls[:place]} <= answered
            for place, call in enumerate(calls)
        )
    )


def a_save_due(sessions: Sessions) -> bool:
    """Say whether a session with a copy is due a save; a child has no copy."""
    return any(save_due(sessions[root]) for root in roots(sessions))


def copies(code_dir: Path) -> set[str]:
    """Give the ids of the copies, by their folders."""
    folder = code_dir / "copies"
    return set(os.listdir(folder)) if folder.is_dir() else set()


def being_made(code_dir: Path, before: set[str]) -> bool:
    """Say whether a copy not in `before` has its folder and no record yet."""
    records = code_dir / "records"
    return any(
        not (records / f"{copy}.json").exists() for copy in copies(code_dir) - before
    )


def exported(code_dir: Path) -> bool:
    """Say whether a tests run's exported tree with something in it is there.

    Only a tests run has a wall marker of its name: the fill of a uv cache
    exports into `checks` too, outside any wall.
    """
    checks = code_dir / "checks"
    if not checks.is_dir():
        return False
    return any(
        (code_dir / "walls" / name).exists()
        and (checks / name / "tree").is_dir()
        and any((checks / name / "tree").iterdir())
        for name in os.listdir(checks)
    )


def question(sessions: Sessions) -> str | None:
    """Give the summary of the first question asked, or None."""
    for events in sessions.values():
        for e in events:
            if e.type == APPROVAL_ASKED:
                return str(e.payload.get("summary"))
    return None


def turned_away(store: Path, sessions: Sessions) -> str | None:
    """Give a session that was told it cannot work in its copy, or None.

    Such a session is closed with no run, so it would never end. Only a
    session no run has started in is read for it.
    """
    for session in roots(sessions):
        if any(e.type == RUN_STARTED for e in sessions[session]):
            continue
        notice = workspace_notice_out_id(session)
        if any(row.out_id == notice for row in outbox_rows(store, session)):
            return session
    return None


def look(service: Service) -> Sessions:
    """Read the sessions once; stop if the service ended or the work cannot go on."""
    alive(service.own, service.process)
    sessions = all_events(service.own.store)
    asked = question(sessions)
    if asked is not None:
        raise SystemExit(f"A question was asked, and no one answers here: {asked}")
    refused = turned_away(service.own.store, sessions)
    if refused is not None:
        raise SystemExit(f"The session {refused} was told it cannot have its copy.")
    return sessions


def restarted(service: Service) -> None:
    """Start the service again, and wait until its new socket is bound.

    The count of recent starts is emptied first, as `service resume` does:
    the kills come minutes apart, so they would put the new start in safe
    mode, which runs no work.
    """
    socket = service.own.store / SOCKET_FILE
    old = socket_file(socket)
    cleared = clear_starts(service.own.store)
    if cleared is not None:
        raise SystemExit(f"The count of starts could not be emptied: {cleared.message}")
    service.process = start_service(service.own)
    deadline = time.monotonic() + READY_S
    # The killed service left its socket file; the new one binds a new file.
    while socket_file(socket) in (None, old):
        alive(service.own, service.process)
        if time.monotonic() > deadline:
            raise SystemExit("The service did not start again.")
        time.sleep(LOOK_S)


def socket_file(socket: Path) -> tuple[int, int] | None:
    """Tell one socket file from another by its inode and change time, or None.

    A file's times come from a clock coarser than the one `time.time` reads,
    so they are compared with each other, never with a time read here.
    """
    try:
        found = socket.stat()
    except FileNotFoundError:
        # Between the new service's unlink of the old file and its bind.
        return None
    return found.st_ino, found.st_mtime_ns


def kills_while(
    service: Service, points: Sequence[Point], done: Probe
) -> tuple[dict[str, str], list[Point]]:
    """Kill and restart the service at each of `points` it is seen at, until `done`.

    Every point is watched at each look, and the service is killed at the
    first one seen. Gives how each point seen went, killed inside its step
    or left by the time the kill landed, and the points never seen.
    """
    went: dict[str, str] = {}
    waiting = list(points)
    deadline = time.monotonic() + REPLY_S
    while waiting:
        sessions = look(service)
        point = next((p for p in waiting if p.seen(sessions)), None)
        if point is not None:
            print(f"Killing the service at the {point.name}.", flush=True)
            service.process.send_signal(signal.SIGKILL)
            service.process.wait()
            inside = point.inside(all_events(service.own.store))
            restarted(service)
            went[point.name] = KILLED if inside else LEFT
            waiting.remove(point)
        elif done(sessions):
            break
        elif time.monotonic() > deadline:
            names = ", ".join(p.name for p in waiting)
            raise SystemExit(f"Waited {REPLY_S:.0f} s for the {names}.")
        else:
            time.sleep(LOOK_S)
    return went, waiting


def wait_until(service: Service, what: str, probe: Probe) -> None:
    """Wait for `probe`, stopping the measurement if the service ends first."""
    deadline = time.monotonic() + REPLY_S
    while not probe(look(service)):
        if time.monotonic() > deadline:
            raise SystemExit(f"Waited {REPLY_S:.0f} s for {what}.")
        time.sleep(1.0)


def saved_more_than_once(events: Sequence[Event]) -> list[str]:
    """Give each saves_first call that more than one save was made for.

    A save is made after the reply or the result before the call, and
    before the call's intent is written. One reply may ask for two such
    calls: every result clears the saved mark, so each gets a save of its
    own, after the result before it.
    """
    twice: list[str] = []
    for index, event in enumerate(events):
        if event.type != TOOL_INTENT or event.payload.get("name") not in SAVES_FIRST:
            continue
        since = max(
            (
                i
                for i in range(index)
                if events[i].type in (MODEL_RESPONSE, TOOL_RESULT)
            ),
            default=-1,
        )
        saves = sum(1 for e in events[since + 1 : index] if e.type == WORKSPACE_SAVED)
        if saves > 1:
            twice.append(f"{event.session_id}:{event.seq}")
    return twice


def results_twice(events: Sequence[Event]) -> list[str]:
    """Give each call of a reply that has more than one result.

    A call's id is one of a kind only within its reply, so the results are
    counted from each reply to the next.
    """
    twice: list[str] = []
    seen: set[str] = set()
    for e in events:
        if e.type == MODEL_RESPONSE:
            seen = set()
        elif e.type == TOOL_RESULT:
            call = str(e.payload.get("call_id"))
            if call in seen:
                twice.append(f"{e.session_id}:{e.seq}")
            seen.add(call)
    return twice


def runs_replied_twice(events: Sequence[Event]) -> list[str]:
    """Give each run that has more than one reply."""
    runs = [e.run_id for e in events if e.type == REPLY_READY and e.run_id]
    return sorted({run for run in runs if runs.count(run) > 1})


@dataclass(frozen=True, slots=True)
class Left:
    """What the measurement found once the service stopped."""

    copy_count: int
    processes: Mapping[int, str]
    files: Sequence[str]


def judged_kills(
    kills: Mapping[str, str],
    sessions: Sessions,
    left: Left,
    before: Mapping[str, str],
    after: Mapping[str, str],
) -> tuple[str, bool]:
    """Say what the restarts left, and whether it holds to the rule."""
    root_ids, per_call = roots(sessions), reviewers_per_call(sessions)
    all_ended = all(runs_ended(events) for events in sessions.values())
    found = {
        "saved twice": [x for e in sessions.values() for x in saved_more_than_once(e)],
        "results twice": [x for e in sessions.values() for x in results_twice(e)],
        "replied twice": [x for e in sessions.values() for x in runs_replied_twice(e)],
    }
    saw = (
        f"points {dict(kills)}; sessions {len(root_ids)}; reviewer children of"
        f" each call {per_call}; runs ended {all_ended}; copies {left.copy_count};"
        f" {found}; processes left {dict(left.processes)}; files left"
        f" {list(left.files)}; prints before {dict(before)}, after {dict(after)}"
    )
    held = (
        [kills.get(point) for point in POINTS] == [KILLED] * len(POINTS)
        and all_ended
        and len(root_ids) == 2
        and bool(per_call)
        and all(count == 1 for count in per_call.values())
        and left.copy_count == len(root_ids)
        and not any(found.values())
        and not left.processes
        and not left.files
        and before == after
    )
    return saw, held


def export_point(code_dir: Path) -> Point:
    """Give the point at which a tests' exported tree is there."""

    def tests(sessions: Sessions) -> bool:
        return exported(code_dir)

    return Point(EXPORT, tests, tests)


def coding_points(service: Service) -> tuple[dict[str, str], list[Point]]:
    """Start the coding chat, and kill the service at its points.

    Gives how each point seen went, and the points the chat never came to.
    """
    code_dir = service.own.root / "copies"

    def done(sessions: Sessions) -> bool:
        return ended(sessions, 1)

    def made(sessions: Sessions) -> bool:
        return being_made(code_dir, set())

    points = (
        Point("create", made, made),
        Point("save", a_save_due, a_save_due),
        Point("child", reviewer_working, reviewer_working),
        export_point(code_dir),
    )
    chat = Terminal.running(command_line(service.own.settings, "code", SHOP))
    try:
        chat.wait_for(PROMPT)
        chat.type(TASK.encode() + b"\n")
        went, unseen = kills_while(service, points, done)
    finally:
        chat.close()
    wait_until(service, "the coding chat's runs to end", done)
    return went, unseen


def review_points(
    service: Service, pull: int, carried: Sequence[Point]
) -> tuple[dict[str, str], list[Point]]:
    """Start the review, and kill the service while it is prepared.

    `carried` are points of the chat it never came to, which the review's
    preparation may come to. Gives how each point seen went, and the points
    never seen.
    """
    code_dir = service.own.root / "copies"
    before = copies(code_dir)

    def new_copy(sessions: Sessions) -> bool:
        return bool(copies(code_dir) - before)

    def preparing(sessions: Sessions) -> bool:
        return roots_running(sessions) < 2

    def done(sessions: Sessions) -> bool:
        return ended(sessions, 2)

    points = (Point("review preparation", new_copy, preparing), *carried)
    review = Terminal.running(
        command_line(service.own.settings, "review", REPO, str(pull))
    )
    try:
        went, unseen = kills_while(service, points, done)
    finally:
        review.close()
    wait_until(service, "the review's runs to end", done)
    return went, unseen


def carried_to_review(unseen: Sequence[Point]) -> list[Point]:
    """Give the points the chat never came to that the review may come to.

    The review's preparation runs the tests on an export, as `run_tests` does.
    """
    return [point for point in unseen if point.name == EXPORT]


def joined_kills(
    coding: Mapping[str, str], review: Mapping[str, str], unseen: Sequence[Point]
) -> dict[str, str]:
    """Join how the stages' points went; one neither stage saw was passed."""
    went = {**coding, **review}
    return went | {p.name: PASSED for p in unseen if p.name not in went}


def stopped(service: Service) -> str:
    """Stop the service last started, and say how it ended.

    A stop that fails kills the service, and is told here rather than
    raised, so the error that ended the measurement is not hidden by it.
    """
    try:
        return f"with {stop_service(service.process)}"
    except SystemExit as failed:
        return f"only by a kill: {failed}"


def cleared_up(own: Own) -> dict[int, str]:
    """Kill every process the measurement left, and give them."""
    runs = run_scratches(own.root / "copies")
    processes = left_processes(own.root, *runs)
    end_left(processes)
    if processes:
        print(f"Processes left, now killed: {processes}", flush=True)
    return processes


def measured(own: Own, pull: int) -> tuple[dict[str, str], Sessions, Left]:
    """Run the work with its kills, then give what the rule reads.

    Whatever stops the work, the service is stopped and every process left
    is killed before the measurement's folder is removed under them.
    """
    service = Service(own, start_service(own))
    kills: dict[str, str] = {}
    try:
        ready(own, service.process)
        coding, unseen = coding_points(service)
        carried = carried_to_review(unseen)
        review, still = review_points(service, pull, carried)
        kills = joined_kills(coding, review, [*unseen, *still])
    finally:
        print(f"The service stopped {stopped(service)}.", flush=True)
        processes = cleared_up(own)
        store_read(own.store)
    code_dir = own.root / "copies"
    left = Left(len(copies(code_dir)), processes, left_files(code_dir))
    return kills, all_events(own.store), left


def local_problem(settings: Path) -> str | None:
    """Say why the local model's server cannot take the calls, or None."""
    config = load_config(settings)
    local = next((m.local for m in config.models if m.name == LOCAL), None)
    if local is None:
        return "the settings name no local model"
    try:
        with urllib.request.urlopen(f"{local.base_url}/health", timeout=5):
            return None
    except (urllib.error.URLError, OSError) as error:
        return f"the local model's server at {local.base_url} does not answer: {error}"


def local_only(text: str) -> str:
    """Give the settings `text` with every route on the local model, and no other.

    The frontier model's table is cut up to the next model's, so its prices
    and the comment above the next table go with it; the comment above the
    frontier's own table stays, a line of a file that is removed after.
    """
    text = replaced_once(text, *LOCAL_ROUTE)
    if text.count(FRONTIER_TABLE) != 1:
        raise SystemExit("lamplighter.toml no longer holds one frontier model table")
    start = text.index(FRONTIER_TABLE)
    end = text.find("[[models]]", start + len(FRONTIER_TABLE))
    if end == -1:
        raise SystemExit("lamplighter.toml has no model table after the frontier's")
    return text[:start] + text[end:]


def shop_print(shop: Path) -> dict[str, str]:
    """Give the made-up repository's print, as the checkouts' are given."""
    return {str(shop): checkout_print(shop)}


def main() -> int:
    """Measure the kills, and judge what the restarts left."""
    pull = int(sys.argv[1])
    head, refused = pull_facts(pull)
    problem = checkout_problem() or refused or head_problem(head)
    if problem is not None:
        raise SystemExit(f"Not measured: {problem}.")
    author = f"{git('config', 'user.name')} <{git('config', 'user.email')}>"
    with coding_settings("kills", author) as (own, _):
        shop = scratch_repository(own.root / SHOP, shop_files(own.root))
        text = local_only(own.settings.read_text())
        own.settings.write_text(text + shop_entry(shop))
        problem = local_problem(own.settings)
        if problem is not None:
            raise SystemExit(f"Not measured: {problem}.")
        before = {**checkout_prints(), **shop_print(shop)}
        kills, sessions, left = measured(own, pull)
        after = {**checkout_prints(), **shop_print(shop)}
    saw, held = judged_kills(kills, sessions, left, before, after)
    rule = (
        "every point killed inside its step; every run ended; two sessions that"
        " are no child, and as many copies; at least one reviewer child, and no"
        " review_change call with two; no call saved twice; no call with two"
        " results; no run replied twice; no process left; no tests' run,"
        " removal or wall file left; the checkouts print the same"
    )
    return judged("Kills during coding and review", saw, rule, held)


if __name__ == "__main__":
    raise SystemExit(main())
