"""The queue of Mac checks, on a made-up repository and made-up commands.

The repository's own Makefile says what `make mac-check` does, and a folder
of made-up programs stands in for those only a Mac has.
"""

import contextlib
import fcntl
import os
import signal
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import pytest

from scripts.mac_checks import __main__ as command_line
from scripts.mac_checks import check_commit as checking
from scripts.mac_checks.one_command import Clocks, Ended, environment, run_command
from scripts.mac_checks.waiting_line import WaitingLine
from tests.bench_kit import git
from tests.process_state import is_running

ROOT = Path(__file__).resolve().parent.parent
REAL = Clocks(wall=time.time, awake=time.monotonic)
PASSED = {"app": Ended("passed", 3, 0)}


def program(folder: Path, name: str, text: str) -> None:
    file = folder / name
    file.write_text(f"#!/bin/sh\n{text}\n")
    file.chmod(0o755)


def wait_for(there: Callable[[], bool]) -> None:
    end = time.monotonic() + 20
    while not there():
        assert time.monotonic() < end, "it never came"
        time.sleep(0.02)


@dataclass(frozen=True)
class Queue:
    """A home folder with the queue's clone in it, and GitHub's side of it."""

    home: Path
    github: Path

    @property
    def folder(self) -> Path:
        return self.home / "lamplighter-mac-checks"

    def commit(self, makefile: str, branch: str = "work") -> str:
        git(self.github, "checkout", "-q", "-B", branch)
        (self.github / "Makefile").write_text(makefile)
        git(self.github, "add", "-A")
        git(self.github, "commit", "-q", "--allow-empty", "-m", "Made up")
        return self.head()

    def head(self) -> str:
        done = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=self.github,
            capture_output=True,
            text=True,
            check=True,
        )
        return done.stdout.strip()

    def start(self, *arguments: str) -> subprocess.Popen[str]:
        env = os.environ | {
            "HOME": str(self.home),
            "PATH": f"{self.home / 'programs'}:{os.environ['PATH']}",
            "ANTHROPIC_API_KEY": "made-up-key",
        }
        return subprocess.Popen(
            [sys.executable, "-m", "scripts.mac_checks", *arguments],
            cwd=ROOT,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )

    def ask(self, *arguments: str) -> str:
        return self.start(*arguments).communicate(timeout=60)[0]


@pytest.fixture
def queue(tmp_path: Path) -> Queue:
    github = tmp_path / "github"
    github.mkdir()
    git(github, "init", "-q", "-b", "next")
    git(github, "commit", "-q", "--allow-empty", "-m", "Made up")
    made = Queue(home=tmp_path / "home", github=github)
    made.folder.mkdir(parents=True)
    git(tmp_path, "clone", "-q", str(github), str(made.folder / "repo"))
    programs = made.home / "programs"
    programs.mkdir()
    program(programs, "caffeinate", 'shift; exec "$@"')
    return made


def test_a_commit_is_checked_and_its_output_kept(queue: Queue) -> None:
    good = queue.commit("mac-check:\n\t@echo built it\n")
    bad = queue.commit("mac-check:\n\t@echo broke it; exit 1\n", branch="other")
    assert "waits" in queue.ask("add", good, "app", "--asked-by", "A thread")
    queue.ask("add", bad, "app", "--asked-by", "Another thread")

    said = queue.ask("run", "mac")

    assert "app: passed" in said.split(f"2  {bad[:12]}")[0]
    assert "app: failed" in said
    output = queue.folder / "output"
    assert "built it" in (output / "mac" / "1" / "app.txt").read_text()
    assert "broke it" in (output / "mac" / "2" / "app.txt").read_text()
    shown = queue.ask("show", "mac")
    assert "for A thread" in shown and "for Another thread" in shown


def test_a_commit_starts_clean_and_its_checks_share_what_they_build(
    queue: Queue,
) -> None:
    (queue.github / ".gitignore").write_text("build/\n")
    commit = queue.commit(
        "mac-check:\n\t@test ! -e build && mkdir build\n"
        "mac-link-check:\n\t@test -e build\n"
    )
    for _ in range(2):
        queue.ask("add", commit, "app", "link", "--asked-by", "A thread")

    assert queue.ask("run", "mac").count(": passed") == 4


def test_a_second_run_leaves_the_work_to_the_first(queue: Queue) -> None:
    go_on = queue.home / "go-on"
    commit = queue.commit(
        f"mac-check:\n\t@while ! test -e {go_on}; do sleep 0.05; done\n"
    )
    queue.ask("add", commit, "app", "--asked-by", "A thread")
    first = queue.start("run", "mac")
    wait_for(lambda: "running" in queue.ask("show", "mac"))
    queue.ask("add", commit, "app", "--asked-by", "Another thread")

    assert "A run is going on" in queue.ask("run", "mac")

    go_on.touch()
    assert first.communicate(timeout=20)[0].count("app: passed") == 2


def test_a_run_that_starts_while_someone_looks_is_not_sent_away(
    queue: Queue, monkeypatch: pytest.MonkeyPatch
) -> None:
    commit = queue.commit("mac-check:\n")
    queue.ask("add", commit, "app", "--asked-by", "A thread")
    started: list[subprocess.Popen[str]] = []
    lock = fcntl.flock

    def lock_and_start_a_run(file: int, how: int) -> None:
        lock(file, how)
        started.append(queue.start("run", "mac"))
        # Time for the run to meet the lock, which is let go of after this.
        with contextlib.suppress(subprocess.TimeoutExpired):
            started[0].wait(2)

    monkeypatch.setattr(command_line, "HOME", queue.folder)
    monkeypatch.setattr(fcntl, "flock", lock_and_start_a_run)
    command_line.show("mac")

    assert "app: passed" in started[0].communicate(timeout=20)[0]


def test_a_check_gets_no_key_from_the_shell(queue: Queue) -> None:
    commit = queue.commit("mac-check:\n\t@env\n")
    queue.ask("add", commit, "app", "--asked-by", "A thread")
    queue.ask("run", "mac")
    printed = (queue.folder / "output" / "mac" / "1" / "app.txt").read_text()
    assert "HOME=" in printed
    assert "made-up-key" not in printed


def test_a_commit_on_no_branch_is_refused(queue: Queue) -> None:
    queue.commit("mac-check:\n")
    git(queue.github, "checkout", "-q", "--detach")
    git(queue.github, "commit", "-q", "--allow-empty", "-m", "From a fork")
    stranger = queue.head()
    # As a pull request from a fork is held: under no branch's name.
    git(queue.github, "update-ref", "refs/pull/1/head", stranger)
    clone = queue.folder / "repo"
    git(clone, "fetch", "-q", "origin", "refs/pull/1/head")

    said = queue.ask("add", stranger, "app", "--asked-by", "A stranger")

    assert "No branch on GitHub holds" in said
    assert "waits" not in queue.ask("show", "mac")


def test_a_run_that_is_stopped_stops_its_check_and_the_commit_waits_again(
    queue: Queue,
) -> None:
    marks = queue.home / "marks"
    # The first time it stays, and the second time it ends well.
    stays = f"echo $$$$ >> {marks}; test `wc -l < {marks}` -gt 1 || sleep 60"
    commit = queue.commit(f"mac-check:\n\t@{stays}\n")
    queue.ask("add", commit, "app", "--asked-by", "A thread")
    first = queue.start("run", "mac")
    wait_for(lambda: marks.exists() and bool(marks.read_text()))
    assert "running" in queue.ask("show", "mac")

    first.send_signal(signal.SIGTERM)
    first.communicate(timeout=20)
    assert "stopped, and waits for a run" in queue.ask("show", "mac")

    wait_for(lambda: not is_running(int(marks.read_text())))
    assert "app: passed" in queue.ask("run", "mac")


def test_pictures_that_are_new_or_differ_are_kept(queue: Queue) -> None:
    gallery = queue.github / "mac" / "Gallery" / "screens"
    gallery.mkdir(parents=True)
    (gallery / "Saved.png").write_bytes(b"saved")
    program(
        queue.home / "programs",
        "swift",
        "echo new > screens/New.png\n"
        'mkdir -p "$SNAPSHOT_ARTIFACTS"; echo other > "$SNAPSHOT_ARTIFACTS/Saved.png"\n'
        "exit 1",
    )
    commit = queue.commit("")
    queue.ask("add", commit, "pictures", "--asked-by", "A thread")

    assert "pictures: failed" in queue.ask("run", "mac")

    pictures = queue.folder / "output" / "mac" / "1" / "pictures"
    kept = {str(file.relative_to(pictures)) for file in pictures.rglob("*.png")}
    assert kept == {"new/screens/New.png", "differing/Saved.png"}


def test_a_check_that_cannot_start_ends_its_own_commit_and_not_the_queue(
    queue: Queue,
) -> None:
    commit = queue.commit("mac-check:\n")
    queue.ask("add", commit, "pictures", "--asked-by", "A thread")
    queue.ask("add", commit, "app", "--asked-by", "Another thread")

    said = queue.ask("run", "mac")

    assert "pictures: could not run: " in said and "mac/Gallery" in said
    assert "app: passed" in said


def test_a_branchs_name_is_refused(queue: Queue) -> None:
    queue.commit("mac-check:\n")
    said = queue.ask("add", "origin/work", "app", "--asked-by", "A thread")
    assert "No branch on GitHub holds" in said


def test_what_git_says_is_shown_when_it_refuses(queue: Queue) -> None:
    commit = queue.commit("mac-check:\n")
    queue.github.rename(queue.home / "gone")
    said = queue.ask("add", commit, "app", "--asked-by", "A thread")
    assert "git fetch: fatal:" in said
    assert "Traceback" not in said


def test_commits_added_at_the_same_moment_each_get_a_place(queue: Queue) -> None:
    commit = queue.commit("mac-check:\n")
    adding = [
        queue.start("add", commit, "app", "--asked-by", f"Thread {n}") for n in range(4)
    ]
    for one in adding:
        one.communicate(timeout=60)
    shown = queue.ask("show", "mac")
    assert [line.split()[1] for line in shown.splitlines()] == ["1", "2", "3", "4"]


def test_a_run_started_to_outlive_its_terminal_does(queue: Queue) -> None:
    go_on = queue.home / "go-on"
    commit = queue.commit(
        f"mac-check:\n\t@while ! test -e {go_on}; do sleep 0.05; done\n"
    )
    queue.ask("add", commit, "app", "--asked-by", "A thread")
    before = signal.signal(signal.SIGHUP, signal.SIG_IGN)
    try:
        running = queue.start("run", "mac")
    finally:
        signal.signal(signal.SIGHUP, before)
    wait_for((queue.folder / "output" / "mac" / "1" / "app.txt").exists)
    running.send_signal(signal.SIGHUP)
    go_on.touch()
    assert "app: passed" in running.communicate(timeout=20)[0]


# A gallery that draws what the commit's own file says for each of two
# pictures, and is told by the checkout which of them are not as saved.
GALLERY = """
mkdir -p "$SNAPSHOT_ARTIFACTS"
for name in Diagram Chat; do
    test -e $name.txt && cp $name.txt "$SNAPSHOT_ARTIFACTS/$name.png"
done
run="Test run with 65 tests in 0 suites"
echo "$run failed after 2.1 seconds with $(cat issues) issues."
exit 1
"""


def drawn(queue: Queue, branch: str, issues: int, **pictures: str) -> str:
    gallery = queue.github / "mac" / "Gallery"
    gallery.mkdir(parents=True, exist_ok=True)
    (gallery / "issues").write_text(str(issues))
    for name, text in pictures.items():
        (gallery / f"{name}.txt").write_text(text)
    return queue.commit("", branch=branch)


@pytest.mark.parametrize(
    ("issues", "chat", "said"),
    [
        (2, "old", "passed, with 2 pictures drawn as before this commit"),
        (2, "new", "failed, with 1 pictures drawn as before this commit"),
        # Another test of the gallery failed beside the two pictures.
        (3, "old", "failed, with 2 pictures drawn as before this commit"),
    ],
)
def test_a_picture_this_mac_draws_its_own_way_is_told_from_a_changed_one(
    queue: Queue, issues: int, chat: str, said: str
) -> None:
    program(queue.home / "programs", "swift", GALLERY)
    drawn(queue, "next", 2, Diagram="smooth", Chat="old")
    commit = drawn(queue, "work", issues, Diagram="smooth", Chat=chat)
    queue.ask("add", commit, "pictures", "--asked-by", "A thread")

    assert f"pictures: {said}" in queue.ask("run", "mac")

    pictures = queue.folder / "output" / "mac" / "1" / "pictures"
    left = {file.name for file in (pictures / "differing").rglob("*.png")}
    assert left == ({"Chat.png"} if chat == "new" else set())


def test_a_saved_picture_the_commit_changed_is_never_put_down_to_this_mac(
    queue: Queue,
) -> None:
    program(queue.home / "programs", "swift", GALLERY)
    saved = queue.github / "mac" / "Gallery" / "blocks" / "Diagram.png"
    saved.parent.mkdir(parents=True)
    saved.write_bytes(b"saved")
    drawn(queue, "next", 1, Diagram="smooth")
    saved.write_bytes(b"blank")
    commit = drawn(queue, "work", 1, Diagram="smooth")
    queue.ask("add", commit, "pictures", "--asked-by", "A thread")

    said = queue.ask("run", "mac")

    assert "pictures: failed, with 0 pictures drawn as before this commit" in said


def test_pictures_of_a_commit_next_holds_are_not_compared_with_themselves(
    queue: Queue,
) -> None:
    program(queue.home / "programs", "swift", GALLERY)
    commit = drawn(queue, "next", 1, Diagram="wrong")
    queue.ask("add", commit, "pictures", "--asked-by", "A thread")

    said = queue.ask("run", "mac")

    assert "pictures: failed, compared with nothing: `next` holds this" in said


@pytest.mark.parametrize(
    ("at_the_branch_point", "why"),
    [
        # Its gallery does not compile, so it counts nothing.
        ("broken", "the branch point's drawing broke"),
        # It has no gallery to start in.
        ("missing", "mac/Gallery"),
    ],
)
def test_a_branch_point_that_cannot_be_drawn_is_said_and_stops_no_other_check(
    queue: Queue, at_the_branch_point: str, why: str
) -> None:
    program(queue.home / "programs", "swift", "test -e broken && exit 1\n" + GALLERY)
    if at_the_branch_point == "broken":
        drawn(queue, "next", 1, Diagram="smooth", broken="")
        broken = queue.github / "mac" / "Gallery" / "broken.txt"
        broken.rename(broken.with_suffix(""))
        git(queue.github, "add", "-A")
        git(queue.github, "commit", "-q", "-m", "Made up")
        broken.with_suffix("").unlink()
    drawn(queue, "work", 1, Diagram="smooth")
    commit = queue.commit("mac-link-check:\n", branch="work")
    queue.ask("add", commit, "pictures", "link", "--asked-by", "A thread")

    said = queue.ask("run", "mac")

    assert "pictures: failed, compared with nothing: " in said and why in said
    assert "link: passed" in said
    assert not (queue.folder / "output" / "mac" / "1" / "before" / "copy").exists()


def test_apps_a_commit_only_links_to_are_left_alone(tmp_path: Path) -> None:
    app = tmp_path / "Applications" / "Mine.app"
    app.mkdir(parents=True)
    copy = tmp_path / "copy"
    (copy / "mac").mkdir(parents=True)
    (copy / "mac" / "build").symlink_to(app.parent)
    checking.forget_built_apps(copy)
    assert app.exists()


def with_screen_test(queue: Queue, name: str) -> None:
    screen_tests = queue.github / "mac" / "UITests"
    screen_tests.mkdir(parents=True, exist_ok=True)
    (screen_tests / f"{name}.swift").touch()


def test_only_the_named_screen_tests_run_and_the_result_says_so(queue: Queue) -> None:
    program(queue.home / "programs", "tart", TART)
    with_screen_test(queue, "MemoryUITests")
    with_screen_test(queue, "JobsUITests")
    commit = queue.commit("mac-ui-test:\n\t@echo runs: $(SCREEN_TESTS).\n")
    named = ("--screen-tests", "MemoryUITests", "JobsUITests")
    queue.ask("add", commit, "screens", "--asked-by", "A thread", *named)
    queue.ask("add", commit, "screens", "--asked-by", "Another thread")

    said = queue.ask("run", "machine")

    assert "screens (only MemoryUITests JobsUITests)  for A thread" in said
    assert "screens  for Another thread" in said
    output = queue.folder / "output" / "machine"
    first, second = ((output / n / "screens.txt").read_text() for n in "12")
    assert "runs: MemoryUITests JobsUITests." in first
    assert "runs: ." in second


# The second is a file of helpers, with no test in it.
@pytest.mark.parametrize("name", ["MemroyUITests", "Showing", "../UITests"])
def test_a_screen_test_the_commit_does_not_have_is_refused(
    queue: Queue, name: str
) -> None:
    with_screen_test(queue, "MemoryUITests")
    with_screen_test(queue, "Showing")
    commit = queue.commit("")
    named = ("--screen-tests", "MemoryUITests", name)
    said = queue.ask("add", commit, "screens", "--asked-by", "A thread", *named)
    assert f"That commit has no {name}." in said
    assert queue.ask("show", "machine") == ""


@pytest.mark.parametrize(
    ("named", "options"),
    [
        ("", ""),
        (
            "AUITests BUITests",
            " -only-testing:LamplighterUITests/AUITests"
            " -only-testing:LamplighterUITests/BUITests",
        ),
    ],
)
def test_xcode_is_told_which_screen_tests_to_run(named: str, options: str) -> None:
    done = subprocess.run(
        ["make", "-n", "mac-ui-test", f"SCREEN_TESTS={named}"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    first = done.stdout.split("xcodebuild test ")[1].split("\n#")[0]
    said = " ".join(first.replace("\\\n", " ").split())
    assert said.endswith(f"-quiet{options}")


@pytest.mark.parametrize(
    ("named", "ends"),
    [("", 0), ("MemoryUITests", 0), ("MemoryUITests MemroyUITests", 2)],
)
def test_make_refuses_a_screen_test_that_is_not_there(named: str, ends: int) -> None:
    done = subprocess.run(
        ["make", "named-screen-tests-exist", f"SCREEN_TESTS={named}"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == ends
    assert ("There is no MemroyUITests." in done.stderr) == (ends != 0)


# Stands in for Tart, with a folder as the machine's home. It writes down each
# call, and runs what `exec` is given on this machine.
TART = """
echo "$@" >> "$HOME/calls"
machine="$HOME/machine"
case "$1" in
clone) test ! -e "$machine" && mkdir "$machine" ;;
delete) rm -f "$HOME/shared"; test -e "$machine" && rm -r "$machine" ;;
run)
    for option; do
        case "$option" in
        --dir=code:*:ro) echo "$option" | cut -d: -f2 > "$HOME/shared" ;;
        esac
    done
    sleep 60 ;;
exec)
    shift
    case "$2 $4" in
    # Its desktop is up once it has the folder, as `run` goes on beside this.
    pgrep*) test -s "$HOME/shared" ;;
    *launchctl*) ;;
    *xcresulttool*) cat "$HOME/summary" ;;
    *)
        shared="$(cat "$HOME/shared")"
        given="$(echo "$4" | sed "s|/Volumes/My Shared Files/code|$shared|")"
        cd "$machine" && exec sh -c "$given" ;;
    esac ;;
esac
"""


@pytest.mark.parametrize(
    ("ends", "ran", "said"), [(0, 47, "passed"), (1, 47, "failed"), (0, 0, "failed")]
)
def test_the_screen_tests_run_in_a_machine_made_for_them_and_deleted_after(
    queue: Queue, ends: int, ran: int, said: str
) -> None:
    program(queue.home / "programs", "tart", TART)
    summary = f'"totalTestCount" : {ran},'
    (queue.home / "summary").write_text(summary)
    # What a check that was stopped left behind.
    (queue.home / "machine" / "check").mkdir(parents=True)
    commit = queue.commit(f"mac-ui-test:\n\t@pwd; exit {ends}\n")
    queue.ask("add", commit, "screens", "--asked-by", "A thread")

    assert f"screens: {said}" in queue.ask("run", "machine")

    printed = (queue.folder / "output" / "machine" / "1" / "screens.txt").read_text()
    assert str(queue.home / "machine" / "check") in printed
    assert summary in printed
    assert ("No screen test ran." in printed) == (ran == 0)
    assert not (queue.home / "machine").exists()
    calls = (queue.home / "calls").read_text().splitlines()
    assert [call for call in calls if "launchctl bootout" in call]
    assert calls[-2:] == ["stop screen-check", "delete screen-check"]


def test_a_link_in_the_commit_leads_the_summary_nowhere_else(queue: Queue) -> None:
    program(queue.home / "programs", "tart", TART)
    (queue.home / "summary").write_text('"totalTestCount" : 47,')
    kept = queue.home / "kept"
    kept.write_text("as it was")
    (queue.github / "screens-summary.json").symlink_to(kept)
    commit = queue.commit("mac-ui-test:\n")
    queue.ask("add", commit, "screens", "--asked-by", "A thread")

    assert "screens: passed" in queue.ask("run", "machine")

    assert kept.read_text() == "as it was"


def test_the_screen_tests_hold_up_no_other_check(queue: Queue) -> None:
    commit = queue.commit("mac-check:\n")
    said = queue.ask("add", commit, "screens", "app", "--asked-by", "A thread")
    assert "mac 1" in said and "machine 1" in said

    assert "app: passed" in queue.ask("run", "mac")

    assert "screens  for A thread: waits" in queue.ask("show", "machine")


def test_the_built_apps_are_taken_out_of_the_macs_list(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    told = tmp_path / "told"
    program(tmp_path, "lsregister", f'echo "$@" >> {told}')
    monkeypatch.setattr(checking, "LSREGISTER", str(tmp_path / "lsregister"))
    app = tmp_path / "copy" / "mac" / "build" / "Lamplighter.app"
    app.mkdir(parents=True)

    checking.forget_built_apps(tmp_path / "copy")

    assert told.read_text() == f"-u {app}\n"
    assert not app.exists()


def test_a_frameworks_link_to_its_app_does_not_stop_the_clearing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(checking, "LSREGISTER", "true")
    build = tmp_path / "copy" / "mac" / "build"
    updater = build / "Sparkle.framework" / "Versions" / "B" / "Updater.app"
    updater.mkdir(parents=True)
    (build / "Sparkle.framework" / "Updater.app").symlink_to(updater)

    checking.forget_built_apps(tmp_path / "copy")

    assert not updater.exists()


def test_a_number_is_never_used_again(tmp_path: Path) -> None:
    line = WaitingLine(tmp_path)
    first = line.add("a" * 40, ["app"], "A thread")
    assert line.take() == first
    second = line.add("b" * 40, ["app"], "A thread")
    line.finish(first, PASSED)
    assert line.take() == second
    line.finish(second, PASSED)
    assert line.add("c" * 40, ["app"], "A thread").number == 3
    assert line.done() == [(first, PASSED), (second, PASSED)]


def test_a_command_past_its_limit_is_stopped_with_all_it_started(
    tmp_path: Path,
) -> None:
    # Each child leads a group of its own, as the Swift build's compilers do.
    child = tmp_path / "child"
    started = (
        "import subprocess, sys, time;"
        "child = subprocess.Popen(['sleep', '60'], process_group=0);"
        "open(sys.argv[1], 'w').write(str(child.pid)); time.sleep(60)"
    )
    ended = run_command(
        [sys.executable, "-c", started, str(child)],
        tmp_path,
        limit_seconds=2,
        env=environment(os.environ, {}),
        output=tmp_path / "output.txt",
        clocks=REAL,
    )
    assert ended.outcome == "stopped at its limit"
    pid = int(child.read_text())
    wait_for(lambda: not is_running(pid))


def test_what_a_command_leaves_running_when_it_ends_is_stopped(tmp_path: Path) -> None:
    child = tmp_path / "child"
    ended = run_command(
        ["/bin/sh", "-c", f"sleep 60 & echo $! > {child}"],
        tmp_path,
        limit_seconds=20,
        env=environment(os.environ, {}),
        output=tmp_path / "output.txt",
        clocks=REAL,
    )
    assert ended.outcome == "passed"
    wait_for(lambda: not is_running(int(child.read_text())))


def test_time_the_mac_slept_is_told_apart_from_time_it_ran(tmp_path: Path) -> None:
    wall, awake = iter([100.0, 730.0]), iter([10.0, 40.0])
    clocks = Clocks(wall=lambda: next(wall), awake=lambda: next(awake))
    ended = run_command(["true"], tmp_path, 5, {}, tmp_path / "output.txt", clocks)
    assert ended == Ended("passed", 30, 600)


@pytest.mark.parametrize(
    ("ends", "runs"),
    [
        ([Ended("failed", 5, 60), Ended("passed", 5, 0)], 2),
        ([Ended("failed", 5, 0)], 1),
        ([Ended("passed", 5, 60)], 1),
        ([Ended("failed", 5, 60)] * 3, 3),
    ],
)
def test_a_check_the_mac_slept_in_is_run_again_from_clean_when_it_failed(
    ends: list[Ended], runs: int
) -> None:
    given = iter(ends)
    did: list[str] = []

    def run() -> Ended:
        did.append("run")
        return next(given)

    ended = checking.run_until_awake(run, lambda: did.append("clean"))

    assert ended == ends[-1]
    assert did == ["run", *["clean", "run"] * (runs - 1)]


def test_a_second_stop_waits_until_all_a_check_started_has_ended(
    queue: Queue,
) -> None:
    # The second stop comes at the worst moment: with the check held still.
    program(
        queue.home / "programs",
        "ps",
        f'kill -TERM $PPID; PATH="{os.environ["PATH"]}" exec ps "$@"',
    )
    pid = queue.home / "pid"
    commit = queue.commit(f"mac-check:\n\t@echo $$$$ > {pid}; exec sleep 60\n")
    queue.ask("add", commit, "app", "--asked-by", "A thread")
    running = queue.start("run", "mac")
    wait_for(lambda: pid.exists() and bool(pid.read_text()))

    running.send_signal(signal.SIGTERM)
    running.communicate(timeout=20)

    wait_for(lambda: not is_running(int(pid.read_text())))
