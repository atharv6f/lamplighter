"""Measures one coding chat on lamplighter, through the running service.

    uv run python -m scripts.measure.coding_chat

The service runs on folders of its own, with `[code]` naming this checkout
as `lamplighter` and no remote, so `push_branch` is not even offered and
nothing can be pushed. A made-up task is typed into `lamplighter code
lamplighter` in a pty, then a request to run the tests and one to review
the change. A question the run asks is answered no, and counted. The last
footer's workspace line is then compared with `lamplighter code diff` of
the same copy. It calls the model: a few calls and one reviewer sub-run,
about one to two dollars.

Rule: this checkout and `~/lamplighter-service` print the same before and
after; the last footer's files and lines match `code diff`'s; and the chat
followed its task, so `run_tests` and `review_change` were each called.

A checkout's print is read with git alone, without its optional locks or
your own git settings, so reading it writes nothing: its refs, its HEAD,
its index, its status, the content of each file git does not ignore, and
its git folder's settings, excludes and hooks. A write to an ignored file,
such as one in its `.venv`, is not seen.
"""

import hashlib
import os
import re
import subprocess
from collections.abc import Callable, Sequence
from pathlib import Path

from lamplighter.adapters.owner_socket_server import SOCKET_FILE
from lamplighter.adapters.terminal import PROMPT
from lamplighter.app.code_commands import DIFF_CUT
from lamplighter.core import TOOL_INTENT
from lamplighter.ports import Event
from scripts.measure.coding_settings import (
    REPO,
    RUN_SECONDS,
    TEST_SECONDS,
    checkout_problem,
    coding_settings,
)
from scripts.measure.job_ending import alive
from scripts.measure.lamplighter_cli import command_line, lamplighter
from scripts.measure.own_service import start_service, stop_service
from scripts.measure.own_settings import REPO_ROOT, Own
from scripts.measure.session_cost import spent
from scripts.measure.store_reading import read_session, session_ids
from scripts.measure.verdict import judged
from scripts.measure.waiting import until
from tests.pty_terminal import CTRL_D, Terminal

SERVICE_CHECKOUT = Path.home() / "lamplighter-service"
# A coding run may take as long as `[code]` lets it. A review first runs the
# suite on the head, as long as `[code]` lets the tests take, and then its
# run; so a reply gets both, and ten minutes more.
REPLY_S = TEST_SECONDS + RUN_SECONDS + 600.0
READY_S = 120.0
# Each read of the screen waits this long before looking for a question.
LOOK_S = 5.0
# The line of the session's copy, which ends every reply of a coding run.
FOOTER = "[Workspace "
# Every question, yours or a sub-run's, has this sentence in its text.
QUESTION = "Type yes to run it once, or no."
WORKSPACE_LINE = re.compile(
    r"\[Workspace ([A-Za-z0-9][A-Za-z0-9_-]*): (\d+) files?, \+(\d+) -(\d+)\."
)
CALLED = ("run_tests", "review_change")
MESSAGES = (
    "Add a module src/lamplighter/core/word_count.py with a one-line module"
    " docstring and one pure function `count_words(text: str) -> int`, with a"
    " docstring, that counts the words split on whitespace. Add"
    " tests/test_word_count.py with three cases. Do not push anything.",
    "Run the repository's tests with run_tests, and tell me the outcome.",
    "Now have the change reviewed with review_change, and tell me what the"
    " review found. Do not push anything.",
)

type Counts = tuple[int, int, int]


# Your own git settings are left out, so none of them, such as a file
# system monitor, starts anything that writes into the checkout.
_GIT_ALONE = {"GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull}
_GIT = ("git", "--no-optional-locks", "-c", "core.fsmonitor=false")
# The files of a checkout's git folder, other than its refs and objects,
# that change what git does there: a line in `info/exclude` hides a new
# file from every listing, and a hook runs at the next commit.
_GIT_FILES = ("config", "info", "hooks")


def git_output(folder: Path, *words: str) -> bytes:
    """Give what a git command that writes nothing prints in `folder`."""
    return _git(folder, *words, check=True).stdout


def _git(folder: Path, *words: str, check: bool) -> subprocess.CompletedProcess[bytes]:
    environment = {**os.environ, **_GIT_ALONE}
    line = [*_GIT, "-C", str(folder), *words]
    return subprocess.run(line, capture_output=True, check=check, env=environment)


def checkout_print(folder: Path) -> str:
    """Give a hash of what git sees in the checkout, or say it is not there.

    Porcelain `git diff` is not used: it saves the index again when a
    file's times changed and its content did not, which `status` without
    optional locks never does. The files' own bytes are read instead.
    """
    if not folder.is_dir():
        return "absent"
    digest = hashlib.sha256()
    digest.update(_framed(_head_name(folder)))
    for words in (
        ("for-each-ref", "--format=%(refname) %(objectname)"),
        ("rev-parse", "HEAD"),
        ("ls-files", "-z", "--stage"),
        ("status", "--porcelain=v1", "-z", "--untracked-files=all"),
    ):
        digest.update(_framed(git_output(folder, *words)))
    listed = ("ls-files", "-z", "--cached", "--others", "--exclude-standard")
    for name in git_output(folder, *listed).split(b"\0"):
        if name:
            digest.update(_framed(name))
            digest.update(_framed(_content(folder / os.fsdecode(name))))
    git_dir = Path(
        os.fsdecode(git_output(folder, "rev-parse", "--absolute-git-dir").strip())
    )
    for path in _git_files(git_dir):
        digest.update(_framed(os.fsencode(path.relative_to(git_dir))))
        digest.update(_framed(_content(path)))
    return digest.hexdigest()[:16]


def _git_files(git_dir: Path) -> list[Path]:
    # Each of the files that change what git does, in one order every time.
    found: list[Path] = []
    for name in _GIT_FILES:
        top = git_dir / name
        found += [top] if not top.is_dir() else sorted(top.rglob("*"))
    return found


def _head_name(folder: Path) -> bytes:
    # `symbolic-ref -q` exits 1 on a detached HEAD, which is an answer too.
    ran = _git(folder, "symbolic-ref", "-q", "HEAD", check=False)
    return ran.stdout if ran.returncode == 0 else b"detached"


def _content(path: Path) -> bytes:
    # git lists an untracked link as itself, and a repository inside the
    # checkout as its folder, whose files it does not look into. A tracked
    # file deleted from the folder is still listed.
    if path.is_symlink():
        return os.fsencode(os.readlink(path))
    if path.is_file():
        return path.read_bytes()
    return b"folder" if path.is_dir() else b"missing"


def _framed(data: bytes) -> bytes:
    # Each part goes in with its length, so no two lists of parts hash alike.
    return len(data).to_bytes(8, "big") + data


def checkout_prints() -> dict[str, str]:
    """Give the print of this checkout and of the service's checkout."""
    return {
        str(REPO_ROOT): checkout_print(REPO_ROOT),
        str(SERVICE_CHECKOUT): checkout_print(SERVICE_CHECKOUT),
    }


def reply_end(
    terminal: Terminal, at: int, seconds: float, answer: Callable[[str], str]
) -> tuple[int, list[str]]:
    """Read one reply to the prompt after its footer, typing an answer to each question.

    `answer` is given the screen from the last question, or from `at`, to
    the end of the new question's line, and gives what to type. Give where
    the reply ends and each answer typed. Stops the measurement when no
    footer shows within `seconds`.
    """
    answers: list[str] = []
    looked = at
    for _ in range(max(1, int(seconds / LOOK_S))):
        footer = terminal.find(FOOTER, at, LOOK_S)
        if footer is not None:
            return terminal.wait_for(f"\n{PROMPT}", footer), answers
        question = terminal.seen.find(QUESTION, looked)
        if question >= 0:
            line_end = terminal.seen.find("\n", question)
            end = len(terminal.seen) if line_end < 0 else line_end
            typed = answer(terminal.seen[looked:end])
            terminal.type(typed.encode() + b"\n")
            answers.append(typed)
            looked = question + len(QUESTION)
    raise SystemExit(f"No reply came. The screen:\n{terminal.seen}")


def answer_no(question: str) -> str:
    """Answer a question no: a coding chat measured alone says yes to nothing."""
    del question
    return "no"


def talk(settings: Path) -> tuple[list[str], int, int]:
    """Type each message into a new coding chat on the repository.

    Give each reply shown, the questions answered no, and the chat's exit
    code once it is left with Ctrl-D.
    """
    terminal = Terminal.running(command_line(settings, "code", REPO))
    replies: list[str] = []
    asked = 0
    try:
        at = terminal.wait_for(PROMPT)
        for text in MESSAGES:
            terminal.type(text.encode() + b"\n")
            end, answers = reply_end(terminal, at, REPLY_S, answer_no)
            asked += len(answers)
            replies.append(terminal.seen[at:end])
            print(terminal.seen[at:end], flush=True)
            at = end
        terminal.type(CTRL_D)
        code = terminal.exit_code()
    finally:
        terminal.close()
    return replies, asked, code


def footer_lines(replies: Sequence[str]) -> list[re.Match[str]]:
    """Give each workspace line of the footers, in the order shown."""
    return [line for reply in replies for line in WORKSPACE_LINE.finditer(reply)]


def footer_counts(line: re.Match[str]) -> Counts:
    """Give the files, lines added and lines removed a workspace line names."""
    return int(line.group(2)), int(line.group(3)), int(line.group(4))


def diff_counts(diff: str) -> Counts | None:
    """Give the files, lines added and lines removed of a diff, or None if cut.

    A line counts only inside a hunk, after its `@@` line, so a file's own
    header lines (`--- a/x`, `+++ b/x`) are never counted, whatever an
    added line holds. `code diff` puts its note of a cut on the last line.
    """
    lines = diff.splitlines()
    if lines and lines[-1] == DIFF_CUT:
        return None
    files: set[str] = set()
    added = removed = 0
    in_hunk = False
    for line in lines:
        if line.startswith("diff --git "):
            # A file that becomes a link, or a link a file, is shown as a
            # removal and an addition under the same header, but is one file.
            files.add(line)
            in_hunk = False
        elif line.startswith("@@"):
            in_hunk = True
        elif in_hunk and line.startswith("+"):
            added += 1
        elif in_hunk and line.startswith("-"):
            removed += 1
    return len(files), added, removed


def tools_called(events: Sequence[Event]) -> set[str]:
    """Give the names of the tools whose intent the events hold."""
    return {
        str(event.payload.get("name")) for event in events if event.type == TOOL_INTENT
    }


def ready(own: Own, child: subprocess.Popen[bytes]) -> None:
    """Wait until the service takes chats on its socket."""

    def listening() -> bool | None:
        alive(own, child)
        return True if (own.store / SOCKET_FILE).exists() else None

    until("the service's socket", READY_S, listening)


def judged_chat(
    before: dict[str, str],
    after: dict[str, str],
    footer: Counts | None,
    counted: Counts | None,
    called: set[str],
) -> tuple[str, bool]:
    """Say what the chat left, and whether it holds to the rule."""
    saw = (
        f"prints before {before}, after {after}; last footer files,+,- {footer};"
        f" code diff files,+,- {counted}; tools called of {CALLED}:"
        f" {sorted(called & set(CALLED))}"
    )
    held = (
        before == after
        and footer is not None
        and footer == counted
        and set(CALLED) <= called
    )
    return saw, held


def chat_measured(own: Own) -> tuple[Counts | None, Counts | None, set[str]]:
    """Run the service and the chat, and give what the rule judges.

    Gives the last footer's counts, `code diff`'s, and the tools called.
    """
    footer = counted = None
    child = start_service(own)
    try:
        ready(own, child)
        replies, asked, code = talk(own.settings)
        print(f"The chat ended with {code}; {asked} questions were answered no.")
        lines = footer_lines(replies)
        for line in lines:
            print(f"Footer: {line.group(0)}")
        if lines:
            footer = footer_counts(lines[-1])
            shown = lamplighter(own.settings, "code", "diff", lines[-1].group(1))
            counted = diff_counts(shown.stdout) if shown.returncode == 0 else None
    finally:
        print(f"The service stopped with {stop_service(child)}.")
        # Read even when the chat stopped the measurement, so a run that
        # failed still says what it spent.
        called = store_read(own.store)
    return footer, counted, called


def store_read(store: Path) -> set[str]:
    """Print what every session in the store spent, and give the tools called."""
    called: set[str] = set()
    if not (store / "state.db").exists():
        return called
    total = 0
    for session in session_ids(store):
        called |= tools_called(read_session(store, session))
        total += spent(store, session)
    print(f"Spent ${total / 1e6:.4f} in all.")
    return called


def main() -> int:
    """Measure one coding chat, and judge what it left."""
    problem = checkout_problem()
    if problem is not None:
        raise SystemExit(f"Not measured: {problem}.")
    before = checkout_prints()
    with coding_settings("coding-chat", None) as (own, _):
        footer, counted, called = chat_measured(own)
    after = checkout_prints()
    saw, held = judged_chat(before, after, footer, counted, called)
    rule = (
        "both checkouts print the same before and after; the last footer's"
        " files, +lines and -lines match code diff's; run_tests and"
        " review_change were both called"
    )
    return judged("A coding chat", saw, rule, held)


if __name__ == "__main__":
    raise SystemExit(main())
