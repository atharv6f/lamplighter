"""The parts of the coding chat measurement that need no service and no model."""

import os
import subprocess
import sys
from pathlib import Path

from lamplighter.app.code_commands import DIFF_CUT
from lamplighter.ports import Event
from scripts.measure.coding_chat import (
    LOOK_S,
    PROMPT,
    QUESTION,
    TOOL_INTENT,
    answer_no,
    checkout_print,
    diff_counts,
    footer_counts,
    footer_lines,
    judged_chat,
    reply_end,
    tools_called,
)
from tests.pty_terminal import Terminal

# A made-up change: one file changed, one added, and an added line that
# looks like a file's header line.
DIFF = """\
diff --git a/notes.txt b/notes.txt
index 1111111..2222222 100644
--- a/notes.txt
+++ b/notes.txt
@@ -1,3 +1,3 @@
 first
-second
+++ not a header
 third
diff --git a/made_up.py b/made_up.py
new file mode 100644
index 0000000..3333333
--- /dev/null
+++ b/made_up.py
@@ -0,0 +1,2 @@
+-- also not a header
+x = 1
\\ No newline at end of file
"""


def test_a_diff_counts_its_files_and_the_lines_of_its_hunks_alone() -> None:
    assert diff_counts(DIFF) == (2, 3, 1)


def test_a_cut_diff_gives_no_counts() -> None:
    assert diff_counts(f"{DIFF}{DIFF_CUT}\n") is None


def test_a_file_that_becomes_a_link_counts_as_one_file() -> None:
    retyped = (
        "diff --git a/made_up.txt b/made_up.txt\ndeleted file mode 100644\n"
        "--- a/made_up.txt\n+++ /dev/null\n@@ -1 +0,0 @@\n-made up\n"
        "diff --git a/made_up.txt b/made_up.txt\nnew file mode 120000\n"
        "--- /dev/null\n+++ b/made_up.txt\n@@ -0,0 +1 @@\n+elsewhere.txt\n"
    )
    assert diff_counts(retyped) == (1, 1, 1)


def test_the_cut_note_inside_a_file_is_counted_as_a_line() -> None:
    quoted = DIFF.replace("+x = 1", f"+{DIFF_CUT}")
    assert diff_counts(quoted) == (2, 3, 1)


def test_a_binary_file_counts_as_a_file_with_no_lines() -> None:
    binary = (
        "diff --git a/picture.png b/picture.png\nnew file mode 100644\n"
        "Binary files /dev/null and b/picture.png differ\n"
    )
    assert diff_counts(binary) == (1, 0, 0)


def test_the_footer_s_workspace_lines_are_read_and_a_failed_save_s_is_not() -> None:
    replies = [
        "Done.\n[Changed: ran 1 command.]\n[Workspace made-up-1: 1 file, +3 -0. Tests:"
        " not run on this snapshot.]\n",
        "[Workspace made-up-1: not saved: the disk is full.]\n",
        "[Workspace made-up-1: 2 files, +12 -4. Tests: passed on this snapshot.]\n",
    ]
    lines = footer_lines(replies)
    assert [footer_counts(line) for line in lines] == [(1, 3, 0), (2, 12, 4)]
    assert lines[-1].group(1) == "made-up-1"


def event(seq: int, kind: str, name: str) -> Event:
    """Make one made-up event of a run."""
    return Event(
        session_id="made-up-session",
        seq=seq,
        pos=seq,
        event_id=f"made-up-{seq}",
        type=kind,
        v=1,
        payload={"name": name},
        at="2026-01-01T00:00:00.000000Z",
        run_id="made-up-run",
        step=1,
        duration_ms=None,
        cause=None,
    )


def test_the_tools_called_are_read_from_intents_alone() -> None:
    events = [
        event(1, TOOL_INTENT, "run_tests"),
        event(2, "tool_result", "review_change"),
    ]
    assert tools_called(events) == {"run_tests"}


PRINTS = {"/made/up": "0123456789abcdef"}
CALLED = {"run_tests", "review_change", "write_file"}


def test_a_chat_that_left_both_checkouts_and_matches_code_diff_holds() -> None:
    assert judged_chat(PRINTS, PRINTS, (2, 3, 1), (2, 3, 1), CALLED)[1]


def test_a_chat_that_changed_a_checkout_fails() -> None:
    after = {"/made/up": "fedcba9876543210"}
    assert not judged_chat(PRINTS, after, (2, 3, 1), (2, 3, 1), CALLED)[1]


def test_a_footer_unlike_code_diff_fails() -> None:
    assert not judged_chat(PRINTS, PRINTS, (2, 3, 1), (2, 3, 2), CALLED)[1]
    assert not judged_chat(PRINTS, PRINTS, None, None, CALLED)[1]


def test_a_chat_that_never_had_the_change_reviewed_fails() -> None:
    called = {"run_tests", "write_file"}
    assert not judged_chat(PRINTS, PRINTS, (2, 3, 1), (2, 3, 1), called)[1]


def git(folder: Path, *words: str) -> None:
    """Run a git command in the made-up repository."""
    line = ["git", "-C", str(folder), "-c", "user.name=Made Up"]
    line += ["-c", "user.email=made-up@example.invalid", *words]
    subprocess.run(line, check=True, capture_output=True)


def made_up_repository(folder: Path) -> Path:
    """Make a repository with one commit and an ignored folder."""
    folder.mkdir()
    git(folder, "init", "-q", "-b", "main")
    (folder / ".gitignore").write_text("ignored/\n")
    (folder / "kept.txt").write_text("one\n")
    git(folder, "add", ".")
    git(folder, "commit", "-q", "-m", "made up")
    (folder / "ignored").mkdir()
    return folder


def test_a_checkout_s_print_changes_with_each_kind_of_change(tmp_path: Path) -> None:
    repo = made_up_repository(tmp_path / "repo")
    first = checkout_print(repo)
    assert checkout_print(repo) == first
    (repo / "ignored" / "cache.txt").write_text("not seen\n")
    assert checkout_print(repo) == first
    prints = {first}
    (repo / "new.txt").write_text("a\n")
    prints.add(checkout_print(repo))
    (repo / "new.txt").write_text("b\n")
    prints.add(checkout_print(repo))
    (repo / "new.txt").unlink()
    (repo / "kept.txt").write_text("two\n")
    prints.add(checkout_print(repo))
    (repo / "kept.txt").write_text("three\n")
    prints.add(checkout_print(repo))
    git(repo, "checkout", "-q", "kept.txt")
    git(repo, "branch", "made-up-branch")
    prints.add(checkout_print(repo))
    git(repo, "checkout", "-q", "--detach")
    prints.add(checkout_print(repo))
    (repo / "hidden.txt").write_text("hidden\n")
    (repo / ".git" / "info").mkdir(exist_ok=True)
    (repo / ".git" / "info" / "exclude").write_text("hidden.txt\n")
    prints.add(checkout_print(repo))
    (repo / ".git" / "hooks" / "pre-commit").write_text("#!/bin/sh\n")
    prints.add(checkout_print(repo))
    git(repo, "add", "-f", "hidden.txt")
    prints.add(checkout_print(repo))
    # Only the index changes: the folder and the status stay as they were.
    (repo / "kept.txt").write_text("staged\n")
    git(repo, "add", "kept.txt")
    (repo / "kept.txt").write_text("in the folder\n")
    prints.add(checkout_print(repo))
    (repo / "kept.txt").write_text("staged again\n")
    git(repo, "add", "kept.txt")
    (repo / "kept.txt").write_text("in the folder\n")
    prints.add(checkout_print(repo))
    assert len(prints) == 12


def test_reading_a_checkout_s_print_writes_nothing(tmp_path: Path) -> None:
    repo = made_up_repository(tmp_path / "repo")
    index = repo / ".git" / "index"
    before = index.read_bytes()
    # The file's times change and its content does not, which makes
    # porcelain `git diff` save the index again.
    os.utime(repo / "kept.txt", (1_000_000_000, 1_000_000_000))
    checkout_print(repo)
    assert index.read_bytes() == before
    assert not (repo / ".git" / "index.lock").exists()


def test_a_missing_checkout_prints_as_absent(tmp_path: Path) -> None:
    assert checkout_print(tmp_path / "none") == "absent"


# Asks a question, says what was typed back, then works on for longer
# than one look at the screen before it shows a reply's footer and the
# prompt again, as the chat does.
ASKING = f"""
import sys, time
print("Shall I? {QUESTION} It closes soon.", flush=True)
typed = sys.stdin.readline().strip()
print(f"You typed {{typed}}.", flush=True)
time.sleep({LOOK_S} * 1.5)
print("[Workspace made-up-1: 0 files, +0 -0.]", flush=True)
print("{PROMPT}", end="", flush=True)
sys.stdin.readline()
"""


def test_a_question_is_answered_no_and_the_reply_is_read_to_the_prompt() -> None:
    terminal = Terminal.running([sys.executable, "-c", ASKING])
    try:
        shown: list[str] = []

        def answer(screen: str) -> str:
            shown.append(screen)
            return answer_no(screen)

        end, answers = reply_end(terminal, 0, 30.0, answer)
        assert answers == ["no"]
        assert shown == [f"Shall I? {QUESTION} It closes soon."]
        assert "You typed no." in terminal.seen[:end]
        # Only one answer was typed, so only one shows on the screen.
        assert terminal.seen[:end].count("\nno\n") == 1
        assert terminal.seen[:end].endswith(f"\n{PROMPT}")
    finally:
        terminal.close()
