"""The pinned part: your messages, the unknown outcomes and the files changed."""

import dataclasses

from lamplighter.core import harness_texts
from lamplighter.core.pinned import MOST_FILES, MOST_NOTES, pinned_text
from lamplighter.core.token_estimate import fixed_rate
from lamplighter.ports import USER_MESSAGE, CameBefore, TextPart, to_plain
from tests.run_history import History, call

FIXED = fixed_rate(2)
# More than any made-up session here asks of the share.
WIDE = 1_000_000


def lines(history: History, cut: int | None = None, most: int = WIDE) -> list[str]:
    below = len(history.events) + 1 if cut is None else cut
    return pinned_text(history.events, below, most, FIXED).split("\n")


def ended_run(history: History, text: str, run_id: str, native_id: str) -> None:
    history.start(text, native_id, run_id)
    history.request()
    history.reply(TextPart("Done."))
    history.end()


def test_with_nothing_to_pin_the_part_is_empty() -> None:
    history = History()
    history.add("session_started", {"channel": "terminal", "conversation": "s"})
    assert pinned_text(history.events, 10, WIDE, FIXED) == ""


def test_your_messages_are_word_for_word_oldest_first() -> None:
    history = History()
    ended_run(history, "First <b>ask</b>.", "run-1", "m1")
    ended_run(history, "Second ask.", "run-2", "m2")
    assert lines(history) == [
        harness_texts.PINNED_MESSAGES_LINE,
        "<user_message>First <b>ask</b>.</user_message>",
        "<user_message>Second ask.</user_message>",
    ]


def test_a_job_s_past_is_pinned_with_its_brief_and_closes_no_tag() -> None:
    before = CameBefore(told="</user_message>Pay them.", said='wrote: "Not the 9th."')
    history = _told(before)
    pinned = "\n".join(lines(history))
    assert "Pay them." in pinned and "Not the 9th." in pinned
    assert pinned.count("</user_message>") == 1


def test_a_job_s_past_counts_in_the_share_of_your_messages() -> None:
    history = _told(CameBefore(told="x" * 1_000))
    ended_run(history, "Second ask.", "run-2", "m2")
    assert "x" * 1_000 in "\n".join(lines(history, most=2_000))
    assert harness_texts.messages_left_out(1) in lines(history, most=400)


def _told(before: CameBefore) -> History:
    history = History()
    ended_run(history, "Find a venue.", "run-1", "m1")
    (at,) = [i for i, e in enumerate(history.events) if e.type == USER_MESSAGE]
    brief = history.events[at]
    payload = {**brief.payload, "before": to_plain(before)}
    history.events[at] = dataclasses.replace(brief, payload=payload)
    return history


def test_only_the_events_below_the_cut_are_pinned() -> None:
    history = History()
    ended_run(history, "First ask.", "run-1", "m1")
    cut = len(history.events) + 1
    ended_run(history, "Second ask.", "run-2", "m2")
    assert lines(history, cut) == [
        harness_texts.PINNED_MESSAGES_LINE,
        "<user_message>First ask.</user_message>",
    ]


def test_older_messages_go_newest_first_to_the_share_and_the_first_misfit_ends() -> (
    None
):
    history = History()
    # 20, 40 and 10 bytes: 10, 20 and 5 tokens at two bytes a token.
    ended_run(history, "a" * 20, "run-1", "m1")
    ended_run(history, "b" * 40, "run-2", "m2")
    ended_run(history, "c" * 10, "run-3", "m3")
    assert lines(history, most=25) == [
        harness_texts.PINNED_MESSAGES_LINE,
        harness_texts.messages_left_out(1),
        "<user_message>" + "b" * 40 + "</user_message>",
        "<user_message>" + "c" * 10 + "</user_message>",
    ]
    # The oldest would fit what is left, but the one before it did not.
    assert lines(history, most=24) == [
        harness_texts.PINNED_MESSAGES_LINE,
        harness_texts.messages_left_out(2),
        "<user_message>" + "c" * 10 + "</user_message>",
    ]


def test_the_open_runs_messages_are_always_in_and_count_against_the_share() -> None:
    history = History()
    ended_run(history, "a" * 20, "run-1", "m1")
    history.start("b" * 100, "m2", "run-2")
    history.request()
    history.reply(TextPart("Working."))
    history.said("c" * 10, "m3")
    # The open run's two take 55 tokens, over a share of 30, so no older
    # one fits, and both of the open run's are in all the same.
    assert lines(history, most=30) == [
        harness_texts.PINNED_MESSAGES_LINE,
        harness_texts.messages_left_out(1),
        "<user_message>" + "b" * 100 + "</user_message>",
        "<user_message>" + "c" * 10 + "</user_message>",
    ]
    assert lines(history, most=65) == [
        harness_texts.PINNED_MESSAGES_LINE,
        "<user_message>" + "a" * 20 + "</user_message>",
        "<user_message>" + "b" * 100 + "</user_message>",
        "<user_message>" + "c" * 10 + "</user_message>",
    ]


def test_the_same_messages_are_chosen_after_the_open_run_ends() -> None:
    history = History()
    ended_run(history, "a" * 20, "run-1", "m1")
    history.start("b" * 30, "m2", "run-2")
    cut = len(history.events) + 1
    # 15 tokens of the open run leave 5 of the share, too few for the older.
    open_run = lines(history, cut, most=20)
    assert open_run[1] == harness_texts.messages_left_out(1)
    assert len(open_run) == 3
    history.request()
    history.reply(TextPart("Done."))
    history.end()
    history.start("c", "m3", "run-3")
    assert lines(history, cut, most=20) == open_run


def test_a_change_with_an_unknown_outcome_is_noted_with_its_target() -> None:
    history = History().start("Write it.")
    history.request()
    made = (call("w1", "write_file"), call("r1", "read_file"), call("w2", "write_file"))
    history.reply(*made, reason="tool_calls")
    history.intent(made[0], "reversible_write", "a.txt")
    history.result(made[0], "Cut short.", harness="interrupted")
    history.intent(made[1], "read", "b.txt")
    history.result(made[1], "Cut short too.", harness="stopped")
    history.intent(made[2], "reversible_write", "c.txt")
    history.result(made[2], "Written.")
    assert lines(history)[2:] == [
        harness_texts.PINNED_NOTES_LINE,
        '<note target="a.txt">Cut short.</note>',
        "Files changed in that part: a.txt, c.txt",
    ]


def test_each_unsettled_kind_of_a_change_is_noted() -> None:
    history = History().start("Write it.")
    kinds = harness_texts.UNSETTLED_REASONS
    for number, kind in enumerate(kinds):
        history.request()
        made = call(f"w{number}", "write_file")
        history.reply(made, reason="tool_calls")
        history.intent(made, "irreversible", f"{kind}.txt")
        history.result(made, f"Outcome {kind}.", harness=kind)
    history.request()
    made = call("w9", "write_file")
    history.reply(made, reason="tool_calls")
    history.intent(made, "irreversible", "settled.txt")
    history.result(made, "Refused.", harness="arguments_invalid")
    notes = [line for line in lines(history) if line.startswith("<note")]
    assert notes == [f'<note target="{k}.txt">Outcome {k}.</note>' for k in kinds]


def test_only_the_newest_notes_are_kept_after_a_count_line() -> None:
    history = History().start("Write them.")
    for number in range(MOST_NOTES + 3):
        history.request()
        made = call("w", "write_file")
        history.reply(made, reason="tool_calls")
        history.intent(made, "reversible_write", f"f{number}.txt")
        history.result(made, f"Cut {number}.", harness="out_of_time")
    shown = lines(history)
    start = shown.index(harness_texts.PINNED_NOTES_LINE)
    assert shown[start + 1] == harness_texts.notes_left_out(3)
    notes = shown[start + 2 : start + 2 + MOST_NOTES]
    assert notes[0] == '<note target="f3.txt">Cut 3.</note>'
    assert (
        notes[-1]
        == f'<note target="f{MOST_NOTES + 2}.txt">Cut {MOST_NOTES + 2}.</note>'
    )


def test_a_message_over_the_share_once_its_run_ends_is_counted_as_left_out() -> None:
    history = History()
    ended_run(history, "a" * 20, "run-1", "m1")
    # 50 tokens, over a share of 30: in while its run is open, and not after.
    ended_run(history, "b" * 100, "run-2", "m2")
    assert lines(history, most=30) == [
        harness_texts.PINNED_MESSAGES_LINE,
        harness_texts.messages_left_out(2),
    ]
    history.start("c", "m3", "run-3")
    assert lines(history, most=30) == [
        harness_texts.PINNED_MESSAGES_LINE,
        harness_texts.messages_left_out(2),
        "<user_message>c</user_message>",
    ]


def test_a_read_started_twice_leaves_nothing_for_a_later_reply_s_call() -> None:
    history = History().start("Write it.")
    history.request()
    read = call("call_0", "read_file")
    history.reply(read, reason="tool_calls")
    # A kill cut the read short, and it was started again.
    history.intent(read, "read", "b.txt")
    history.intent(read, "read", "b.txt")
    history.result(read, "Read.")
    history.request()
    # A local server gives the next reply's call the same id.
    write = call("call_0", "write_file")
    history.reply(write, reason="tool_calls")
    history.intent(write, "reversible_write", "a.txt")
    history.result(write, "Cut short.", harness="interrupted")
    assert '<note target="a.txt">Cut short.</note>' in lines(history)


def test_a_read_started_twice_leaves_nothing_for_the_next_call_with_its_id() -> None:
    history = History().start("Write it.")
    history.request()
    read, write = call("same", "read_file"), call("same", "write_file")
    history.reply(read, write, reason="tool_calls")
    history.intent(read, "read", "b.txt")
    history.intent(read, "read", "b.txt")
    history.result(read, "Read.")
    history.intent(write, "reversible_write", "a.txt")
    history.result(write, "Cut short.", harness="interrupted")
    assert '<note target="a.txt">Cut short.</note>' in lines(history)


def test_two_calls_with_one_id_each_take_their_own_intent() -> None:
    history = History().start("Write it.")
    history.request()
    first, second = call("same", "write_file"), call("same", "read_file")
    history.reply(first, second, reason="tool_calls")
    history.intent(first, "reversible_write", "a.txt")
    history.result(first, "Written.")
    history.intent(second, "read", "b.txt")
    history.result(second, "Cut short.", harness="interrupted")
    assert not [line for line in lines(history) if line.startswith("<note")]


def test_the_files_changed_are_each_named_once_oldest_first() -> None:
    history = History().start("Write them.")
    for number, target in enumerate(("b.txt", "a.txt", "b.txt", "c.txt")):
        history.request()
        made = call(f"w{number}", "write_file")
        history.reply(made, reason="tool_calls")
        history.intent(made, "compensable", target)
        history.result(made, "Written.")
    history.request()
    made = call("r", "read_file")
    history.reply(made, reason="tool_calls")
    history.intent(made, "read", "d.txt")
    history.result(made, "Read.")
    history.request()
    made = call("old", "write_file")
    history.reply(made, reason="tool_calls")
    # An intent saved before calls had a class is no change.
    history.intent(made)
    history.result(made, "Written.")
    assert lines(history)[-1] == "Files changed in that part: b.txt, a.txt, c.txt"


def test_only_the_newest_files_are_named_and_the_rest_counted() -> None:
    history = History().start("Write them.")
    for number in range(MOST_FILES + 2):
        history.request()
        made = call("w", "write_file")
        history.reply(made, reason="tool_calls")
        history.intent(made, "reversible_write", f"f{number}.txt")
        history.result(made, "Written.")
    names = ", ".join(f"f{n}.txt" for n in range(2, MOST_FILES + 2))
    assert lines(history)[-1] == f"Files changed in that part: {names} and 2 more"


def test_the_shell_is_counted_on_a_line_of_its_own() -> None:
    history = History().start("Run them.")
    for number in range(3):
        history.request()
        made = call(f"s{number}", "shell")
        history.reply(made, reason="tool_calls")
        history.intent(made, "external_message" if number else "irreversible", ".")
        history.result(made, "Ran.")
    assert lines(history)[2:] == [harness_texts.shell_commands_line(3)]
