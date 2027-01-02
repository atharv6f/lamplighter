"""Tests of the footer's Undo and Cannot undo lines."""

import dataclasses
from dataclasses import dataclass
from pathlib import Path

from lamplighter.core.footer_undo import cannot_undo_phrases, undo_lines
from lamplighter.core.next_move import EndRun
from lamplighter.core.run_ending import end_run
from lamplighter.core.run_view import RunView, view_of
from lamplighter.core.save_step import saved_payload
from lamplighter.core.undo_plan import NOT_KNOWN
from lamplighter.ports import (
    Action,
    ChangeSet,
    Effect,
    EffectResult,
    Entry,
    Failure,
    JsonObject,
    PutBack,
    Snapshot,
    TextPart,
    Undoer,
    effect_key,
)
from tests.run_history import SESSION, call
from tests.test_undo_made_up import DELETE, connector_change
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


def test_a_command_that_changed_nothing_gives_neither_line(tmp_path: Path) -> None:
    undo = undoing(tmp_path)
    asked = second_run(undo)
    undo.command(lambda work: list(work.iterdir()), reply_seq=asked)

    assert lines(undo) == []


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
        ("the folder was too large to copy", "command"),
        (NOT_KNOWN, "change"),
        ("the folder was too large to copy", "command"),
        (NOT_KNOWN, "command"),
        (NOT_KNOWN, "change"),
    ]

    assert cannot_undo_phrases(reasons) == (
        "2 commands, the folder was too large to copy;"
        f" 2 changes, {NOT_KNOWN}; 1 command, {NOT_KNOWN}"
    )


def test_a_reason_is_made_one_line() -> None:
    assert cannot_undo_phrases([("made-up\n[reason]", "change")]) == (
        "1 change, made-up (reason)"
    )


def file_row(undo: Undoing, reply_seq: int, recipe: JsonObject) -> None:
    """Save a done `write_file` row of the reply at `reply_seq`, with `recipe`."""
    action = Action(
        session_id=SESSION,
        reply_seq=reply_seq,
        call_index=1,
        attempt=0,
        tool="write_file",
        args={"path": "made-up.txt", "content": "made-up"},
        action_class="reversible_write",
        target="made-up.txt",
        effect_key=effect_key(SESSION, reply_seq, 1, 0),
        action_hash="b" * 64,
        outward=False,
        seen_by_others=False,
    )
    begun = run(undo.loop.ledger.begin(action, None, None))
    assert not isinstance(begun, Failure), begun
    done = EffectResult("done", {"text": "Wrote it."}, undo=recipe)
    assert run(undo.loop.ledger.finish(begun.effect.effect_id, done)) is None


def test_a_file_tool_s_recipe_names_the_command_too(tmp_path: Path) -> None:
    for kind in ("remove_file", "restore_file"):
        (tmp_path / kind).mkdir()
        undo = undoing(tmp_path / kind)
        file_row(undo, second_run(undo), {"kind": kind, "root": str(undo.work)})

        assert lines(undo)[0] == f"[Undo at the Mac: lamplighter undo {SESSION} 2]"


def test_a_change_with_no_whole_recipe_gives_no_undo_line(tmp_path: Path) -> None:
    undo = undoing(tmp_path)
    file_row(undo, second_run(undo), {"kind": "no_copy"})

    assert lines(undo) == ["[Cannot undo: 1 change, the folder was too large to copy.]"]


def test_a_started_change_still_not_known_is_named(tmp_path: Path) -> None:
    undo = undoing(tmp_path)
    asked = second_run(undo)
    row = undo.command(lambda work: (work / "a.txt").write_bytes(NEW), reply_seq=asked)
    # Its outcome is not known, as after a kill while the command ran.
    key = effect_key(SESSION, asked, 2, 0)
    begun = dataclasses.replace(row.action, call_index=2, effect_key=key)
    assert not isinstance(run(undo.loop.ledger.begin(begun, None, None)), Failure)

    assert lines(undo)[1:] == [f"[Cannot undo: 1 command, {NOT_KNOWN}.]"]


@dataclass
class FailingChanges:
    """An undoer whose change sets cannot be worked out. Satisfies Undoer."""

    inner: Undoer

    async def changes(self, effect: Effect) -> ChangeSet | Failure:
        return Failure("unavailable", "none", "Made-up read\nfailure.", "test")

    async def now(self) -> dict[str, Entry] | Failure:
        return await self.inner.now()

    async def entry_of(self, path: str) -> Entry | None:
        return await self.inner.entry_of(path)

    async def put_back(
        self, path: str, after: Entry | None, before: Entry | None
    ) -> PutBack | Failure:
        return await self.inner.put_back(path, after, before)


def test_a_change_set_that_fails_is_named_and_the_lines_still_come(
    tmp_path: Path,
) -> None:
    undo = undoing(tmp_path, FailingChanges)
    asked = second_run(undo)
    undo.command(lambda work: (work / "a.txt").write_bytes(NEW), reply_seq=asked)

    assert lines(undo) == [
        f"[Undo at the Mac: lamplighter undo {SESSION} 2]",
        "[Cannot undo: 1 command, its undo could not be worked out: Made-up read"
        " failure..]",
    ]


def answered_run(undo: Undoing) -> tuple[int, int]:
    """Add run 2, which ran a command and answered, and give where it starts.

    It gives the index of the run's first event and the seq of the reply
    that asked for the command. The caller may add events before
    `ended_text` seeds them.
    """
    history = undo.history
    earlier = len(history.events)
    history.start(native_id="m2", run_id="run-2")
    asked = call("call_a", "shell", command="made-up")
    reply = history.step_with(asked)
    history.ran(asked, "[exit code 0]")
    history.request()
    history.reply(TextPart(text="Done."))
    history.checked()
    return earlier, reply.seq


def ended_text(undo: Undoing, earlier: int, reply_seq: int) -> str:
    """Seed run 2, let its command change the folder, end it, give its reply."""
    seed(undo.loop, undo.history.events[earlier:])
    undo.command(lambda work: (work / "a.txt").write_bytes(NEW), reply_seq=reply_seq)
    move = EndRun(reason="done", detail="", kind="reply", text="Done.")
    assert run(end_run(SESSION, open_view(undo), move, None, undo.deps)) is None
    [ready] = undo.of_type("reply_ready")[-1:]
    text = ready.payload["text"]
    assert isinstance(text, str)
    return text


def test_the_reply_s_footer_ends_with_the_undo_line(tmp_path: Path) -> None:
    undo = undoing(tmp_path)
    text = ended_text(undo, *answered_run(undo))

    assert text.endswith(
        f"\n[Changed: ran 1 command.]\n[Undo at the Mac: lamplighter undo {SESSION} 2]"
    )


def test_the_copy_s_line_comes_after_the_undo_line(tmp_path: Path) -> None:
    undo = undoing(tmp_path)
    earlier, reply_seq = answered_run(undo)
    nothing = Snapshot("c" * 40, "t" * 40, (), 0, 0, "", False, None, ())
    undo.history.add("workspace_saved", saved_payload("w1", nothing, None))
    text = ended_text(undo, earlier, reply_seq)

    assert text.endswith(
        f"\n[Undo at the Mac: lamplighter undo {SESSION} 2]"
        "\n[Workspace w1: 0 files, +0 -0. Tests: not run on this snapshot.]"
    )


def test_a_connector_change_with_its_call_names_the_command(tmp_path: Path) -> None:
    undo = undoing(tmp_path)
    connector_change(undo, DELETE, second_run(undo))

    assert lines(undo) == [f"[Undo at the Mac: lamplighter undo {SESSION} 2]"]


def test_a_connector_change_whose_result_lacked_its_call_is_named(
    tmp_path: Path,
) -> None:
    undo = undoing(tmp_path)
    connector_change(undo, {"kind": "result_lacks_undo", "v": 1}, second_run(undo))

    assert lines(undo) == [
        "[Cannot undo: 1 change, its result did not say what to undo.]"
    ]
