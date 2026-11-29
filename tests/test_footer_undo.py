"""Tests of the footer's Undo and Cannot undo lines."""

from pathlib import Path

from lamplighter.core.footer_undo import cannot_undo_phrases, undo_lines
from lamplighter.core.next_move import EndRun
from lamplighter.core.run_ending import end_run
from lamplighter.core.run_view import RunView, view_of
from lamplighter.core.undo_plan import NOT_KNOWN
from lamplighter.ports import Failure, TextPart
from tests.run_history import SESSION, call
from tests.undo_kit import Undoing, run, seed, undoing

NEW = b"made-up new words\n"


def second_run(undo: Undoing) -> int:
    """Open run 2 with one reply that asks for a command, and give its seq."""
    earlier = len(undo.history.events)
    undo.history.start(native_id="m2", run_id="run-2")
    undo.history.request()
    asked = undo.history.step_with(call("call_a", "shell", command="made-up"))
    seed(undo.loop, undo.history.events[earlier:])
    return asked.seq


def open_view(undo: Undoing) -> RunView:
    view = view_of(undo.events())
    assert not isinstance(view, Failure), view
    return view


def lines(undo: Undoing) -> list[str]:
    made = run(undo_lines(SESSION, open_view(undo), undo.rows(), undo.undoer))
    assert not isinstance(made, Failure), made
    return made


def test_a_run_that_copied_the_folder_names_the_command_by_its_number(
    tmp_path: Path,
) -> None:
    undo = undoing(tmp_path)
    asked = second_run(undo)
    undo.command(lambda work: (work / "a.txt").write_bytes(NEW), reply_seq=asked)

    assert lines(undo) == [f"[Undo at the Mac: lamplighter undo {SESSION} 2]"]


def test_a_change_of_an_earlier_run_is_not_this_run_s(tmp_path: Path) -> None:
    undo = undoing(tmp_path)
    undo.command(lambda work: (work / "a.txt").write_bytes(NEW), reply_seq=3)
    second_run(undo)

    assert lines(undo) == []


def test_a_change_that_cannot_be_undone_is_named_with_its_reason(
    tmp_path: Path,
) -> None:
    undo = undoing(tmp_path)
    asked = second_run(undo)

    def into_git(work: Path) -> None:
        (work / ".git").mkdir()
        (work / ".git" / "HEAD").write_bytes(NEW)

    undo.command(into_git, reply_seq=asked)

    # The recipe is whole, so the Undo line is there, and the plan would
    # put the command under "cannot undo".
    assert lines(undo) == [
        f"[Undo at the Mac: lamplighter undo {SESSION} 2]",
        "[Cannot undo: 1 command, it changed git's own files.]",
    ]


def test_a_process_with_no_undoer_gives_neither_line(tmp_path: Path) -> None:
    undo = undoing(tmp_path)
    asked = second_run(undo)
    undo.command(lambda work: (work / "a.txt").write_bytes(NEW), reply_seq=asked)

    made = run(undo_lines(SESSION, open_view(undo), undo.rows(), None))

    assert made == []


def test_the_phrases_count_each_reason_by_its_noun_in_order() -> None:
    reasons = [
        ("the folder was too large to copy", True),
        (NOT_KNOWN, False),
        ("the folder was too large to copy", True),
        (NOT_KNOWN, True),
        (NOT_KNOWN, False),
    ]

    assert cannot_undo_phrases(reasons) == (
        "2 commands, the folder was too large to copy;"
        f" 2 changes, {NOT_KNOWN}; 1 command, {NOT_KNOWN}"
    )


def test_a_reason_is_made_one_line() -> None:
    assert cannot_undo_phrases([("made-up\n[reason]", False)]) == (
        "1 change, made-up (reason)"
    )


def test_the_reply_s_footer_ends_with_the_undo_line(tmp_path: Path) -> None:
    undo = undoing(tmp_path)
    history = undo.history
    earlier = len(history.events)
    history.start(native_id="m2", run_id="run-2")
    asked = call("call_a", "shell", command="made-up")
    reply = history.step_with(asked)
    history.ran(asked, "[exit code 0]")
    history.request()
    history.reply(TextPart(text="Done."))
    history.checked()
    seed(undo.loop, history.events[earlier:])
    undo.command(lambda work: (work / "a.txt").write_bytes(NEW), reply_seq=reply.seq)
    move = EndRun(reason="done", detail="", kind="reply", text="Done.")

    assert run(end_run(SESSION, open_view(undo), move, undo.deps)) is None

    [ready] = undo.of_type("reply_ready")[-1:]
    text = ready.payload["text"]
    assert isinstance(text, str)
    assert text.endswith(
        f"\n[Changed: ran 1 command.]\n[Undo at the Mac: lamplighter undo {SESSION} 2]"
    )
