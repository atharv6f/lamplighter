"""The report a repair's reply carries of the attempts before it, and the footer."""

import dataclasses
from pathlib import Path

from lamplighter.core.attempts import Attempt
from lamplighter.core.attempts_report import attempts_report
from lamplighter.core.check_step import run_check, verdict_payload
from lamplighter.core.next_move import EndRun, RunCheck
from lamplighter.core.run_ending import end_run
from lamplighter.core.run_view import RunView, view_of
from lamplighter.ports import TextPart
from tests.run_history import SESSION, call
from tests.store_samples import action
from tests.test_attempts import verdict_of
from tests.test_run_changes import row
from tests.undo_kit import Undoing, run, seed, undoing

FIRST = Attempt(0, 1, frozenset({4}), verdict_of("fail", "Only 9\nof 12."), "One.")
SECOND = Attempt(1, 2, frozenset({9}), verdict_of("fail", "Still [11]."), "Two.")
# The first attempt wrote a file; the second changed nothing.
WROTE = (row(1, action(reply_seq=4)),)


def test_each_attempt_has_its_verdict_its_evidence_and_what_it_changed() -> None:
    assert attempts_report((FIRST, SECOND), WROTE, True).split("\n") == [
        "[Earlier attempts of this job:]",
        "[First attempt: fail. Only 9 of 12.]",
        "[Changed: wrote file:notes.txt.]",
        # Its evidence is made one line, as the footer's is.
        "[Repair 1: fail. Still (11).]",
    ]


def test_a_last_attempt_that_did_not_end_done_brings_the_newest_held_reply() -> None:
    sent = dataclasses.replace(SECOND, held=None)
    assert attempts_report((FIRST, SECOND), (), False).split("\n")[-2:] == [
        "[The reply of repair 1, which was held:]",
        "Two.",
    ]
    # A repair that took your message sent its reply, so the one held before it comes.
    assert attempts_report((FIRST, sent), (), False).split("\n")[-2:] == [
        "[The reply of the first attempt, which was held:]",
        "One.",
    ]


def test_no_held_reply_comes_after_a_done_attempt_or_when_none_was_held() -> None:
    assert "which was held" not in attempts_report((FIRST, SECOND), (), True)
    sent = dataclasses.replace(FIRST, held=None)
    assert "which was held" not in attempts_report((sent,), (), False)


def failed_attempt(undo: Undoing, commands: int = 1) -> None:
    """End run 2, a job's attempt that ran one command and was held.

    Then open run 3, its repair, which runs `commands` commands of its own
    before its final text.
    """
    history = undo.history
    earlier = len(history.events)
    history.start("Brief.", "m2", "run-2", trigger="job")
    asked = call("call_a", "shell", command="made-up")
    reply = history.step_with(asked)
    history.ran(asked, "[exit code 0]")
    history.request()
    history.reply(TextPart(text="First try."))
    judged = history.add("check_verdict", verdict_payload(verdict_of("fail"), 0, None))
    history.ready("First try.", held=True, repair=True)
    history.end()
    seed(undo.loop, history.events[earlier:])
    undo.command(lambda work: (work / "a.txt").write_bytes(b"one\n"), reply.seq)
    earlier = len(history.events)
    history.start(
        "[Repair 1 of 2.]\nBrief.", "m3", "run-3", trigger="repair", attempt=1
    )
    brief = history.events[-1]
    repair = {"attempt": 1, "verdict_seq": judged.seq}
    history.events[-1] = dataclasses.replace(
        brief, payload={**brief.payload, "repair": repair}
    )
    asked_seqs: list[int] = []
    for place in range(commands):
        asked = call(f"call_{place}", "shell", command="made-up")
        asked_seqs.append(history.step_with(asked).seq)
        history.ran(asked, "[exit code 0]")
    history.request()
    history.reply(TextPart(text="Second try."))
    history.add("check_verdict", verdict_payload(verdict_of("pass"), 1, None))
    seed(undo.loop, history.events[earlier:])
    for seq in asked_seqs:
        name = f"{seq}.txt"
        undo.command(lambda work, name=name: (work / name).write_bytes(b"two\n"), seq)


def repair_view(undo: Undoing) -> RunView:
    view = view_of(undo.events())
    assert isinstance(view, RunView), view
    assert [each.run_number for each in view.earlier] == [2]
    return view


def test_a_repair_s_footer_covers_every_attempt_with_one_undo(tmp_path: Path) -> None:
    undo = undoing(tmp_path)
    failed_attempt(undo)
    move = EndRun(reason="done", detail="", kind="reply", text="Second try.")

    assert run(end_run(SESSION, repair_view(undo), move, None, undo.deps)) is None

    (ready,) = undo.of_type("reply_ready")[-1:]
    assert ready.payload["text"] == (
        "Second try.\n\n[Earlier attempts of this job:]"
        "\n[First attempt: fail. Made up.]\n[Changed: ran 1 command.]"
        "\n\n[Check passed, notes-tidy, which only rules out plain mistakes.]"
        "\n[Changed: ran 2 commands.]"
        f"\n[Undo at the Mac: lamplighter undo {SESSION} 2 --and-later]"
    )
    # No repair follows it, so it keeps no text apart.
    assert ready.payload["own_text"] is None


def test_a_repair_that_did_not_end_done_brings_the_held_reply(tmp_path: Path) -> None:
    undo = undoing(tmp_path)
    failed_attempt(undo)
    view = dataclasses.replace(repair_view(undo), verdict=None)
    move = EndRun(reason="cancelled", detail="", kind="notice", text="Stopped.")

    assert run(end_run(SESSION, view, move, None, undo.deps)) is None

    (ready,) = undo.of_type("reply_ready")[-1:]
    text = ready.payload["text"]
    assert isinstance(text, str)
    assert text.startswith(
        "Stopped.\n\n[Earlier attempts of this job:]"
        "\n[First attempt: fail. Made up.]\n[Changed: ran 1 command.]"
        "\n[The reply of the first attempt, which was held:]\nFirst try."
        "\n\n[Changed: "
    )


def test_a_reply_a_repair_follows_keeps_its_own_text_apart(tmp_path: Path) -> None:
    # Held or sent, as when it took your message, a repair follows it.
    for held in (True, False):
        (tmp_path / str(held)).mkdir()
        undo = undoing(tmp_path / str(held))
        failed_attempt(undo)
        move = EndRun("done", "", "reply", "Second try.", repair=True, held=held)

        assert run(end_run(SESSION, repair_view(undo), move, None, undo.deps)) is None

        (ready,) = undo.of_type("reply_ready")[-1:]
        assert ready.payload["own_text"] == "Second try."
        assert ready.payload["text"] != "Second try."


def test_what_only_an_earlier_attempt_changed_is_in_the_footer(tmp_path: Path) -> None:
    undo = undoing(tmp_path)
    failed_attempt(undo, commands=0)
    move = EndRun(reason="done", detail="", kind="reply", text="Second try.")

    assert run(end_run(SESSION, repair_view(undo), move, None, undo.deps)) is None

    (ready,) = undo.of_type("reply_ready")[-1:]
    text = ready.payload["text"]
    assert isinstance(text, str)
    assert text.endswith(
        "\n\n[Check passed, notes-tidy, which only rules out plain mistakes.]"
        "\n[Changed: ran 1 command.]"
        f"\n[Undo at the Mac: lamplighter undo {SESSION} 2 --and-later]"
    )


def test_a_repair_that_changed_nothing_is_judged_by_what_stands(
    tmp_path: Path,
) -> None:
    # The first attempt did the work, so a repair that rightly leaves it alone
    # is not judged as one that did nothing.
    undo = undoing(tmp_path)
    failed_attempt(undo, commands=0)
    view = dataclasses.replace(repair_view(undo), verdict=None)
    end = EndRun(reason="done", detail="", kind="reply", text="Second try.")
    move = RunCheck(end, stop_pending=False, may_send_back=False)

    assert run(run_check(SESSION, view, move, undo.deps)) is None

    (judged,) = undo.of_type("check_verdict")[-1:]
    evidence = judged.payload["evidence"]
    assert isinstance(evidence, list) and isinstance(evidence[0], dict)
    assert evidence[0]["text"] == "1 change, and it happened."
