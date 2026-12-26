"""The repeat rule, on the calls of a run as the view gives them."""

from lamplighter.core.repeat_rule import deserves_warning, ends_the_run, goes_in_circles
from lamplighter.core.run_view import RunView, view_of
from lamplighter.ports import ToolCallPart
from tests.run_history import History, call, unparsed


def view(history: History) -> RunView:
    made = view_of(history.events)
    assert isinstance(made, RunView), made
    return made


def test_one_per_reply_the_third_is_warned_and_the_fourth_ends_the_run() -> None:
    history = History().start()
    for place in range(3):
        history.step_with(call())
        assert deserves_warning(view(history), place, "same") == (place == 2)
        history.ran(call(), "same")
    history.step_with(call())
    assert ends_the_run(view(history), 3)


def test_four_in_one_reply_all_run_and_the_next_reply_ends_the_run() -> None:
    history = History().start()
    calls = [call(f"call_{n}") for n in range(4)]
    history.step_with(*calls)
    for place, made in enumerate(calls):
        assert not ends_the_run(view(history), place)
        assert deserves_warning(view(history), place, "same") == (place >= 2)
        history.ran(made, "same")
    history.step_with(call("call_x"))
    assert ends_the_run(view(history), 4)


def test_the_same_call_with_a_new_result_each_time_is_never_stopped() -> None:
    history = History().start()
    for place in range(6):
        history.step_with(call(name="current_time"))
        assert not ends_the_run(view(history), place)
        assert not deserves_warning(view(history), place, f"12:0{place}")
        history.ran(call(name="current_time"), f"12:0{place}")


def test_a_different_call_in_between_starts_the_count_again() -> None:
    history = History().start()
    for made in (call(), call(), call(seconds=2), call()):
        history.step_with(made)
        history.ran(made, "same")
    history.step_with(call())
    assert not ends_the_run(view(history), 4)
    assert not deserves_warning(view(history), 4, "same")


def test_a_different_call_after_three_identical_ones_is_run() -> None:
    history = History().start()
    for _ in range(3):
        history.step_with(call())
        history.ran(call(), "same")
    history.step_with(call(seconds=5))
    assert not ends_the_run(view(history), 3)


def test_the_same_broken_call_is_stopped_the_same_way() -> None:
    history = History().start()
    for place in range(3):
        history.step_with(unparsed())
        assert deserves_warning(view(history), place, "bad") == (place == 2)
        history.result(unparsed(), "bad", harness="arguments_unparsed")
    history.step_with(unparsed())
    assert ends_the_run(view(history), 3)


def test_the_same_cut_off_call_is_stopped_the_same_way() -> None:
    history = History().start()
    for _ in range(3):
        history.step_with(call(), reason="max_output")
        history.result(call(), "cut", harness="cut_off")
    history.step_with(call(), reason="max_output")
    assert ends_the_run(view(history), 3)


def test_two_before_is_not_enough_to_end_the_run() -> None:
    history = History().start()
    for _ in range(2):
        history.step_with(call())
        history.ran(call(), "same")
    history.step_with(call())
    assert not ends_the_run(view(history), 2)


READ, WRITE = call(name="read_file"), call(name="write_file")


def rounds(history: History, times: int, *calls: ToolCallPart) -> int:
    """Run the calls `times` over, one per reply, and give how many ran."""
    for _ in range(times):
        for made in calls:
            history.step_with(made)
            history.ran(made, "same")
    return times * len(calls)


def test_a_few_calls_ten_times_round_end_the_run_as_they_begin_again() -> None:
    history = History().start()
    # What came before the circle does not hide it.
    done = rounds(history, 1, call(seconds=9)) + rounds(history, 10, READ, WRITE)
    history.step_with(READ)
    assert goes_in_circles(view(history), done)
    # Neither of the two calls is made twice in a row.
    assert not ends_the_run(view(history), done)


def test_nine_times_round_is_not_enough_to_end_the_run() -> None:
    history = History().start()
    done = rounds(history, 9, READ, WRITE)
    history.step_with(READ)
    assert not goes_in_circles(view(history), done)


def test_a_circle_of_eight_calls_is_found_and_one_of_nine_is_not() -> None:
    for length in (8, 9):
        history = History().start()
        calls = [call(seconds=n) for n in range(length)]
        done = rounds(history, 10, *calls)
        history.step_with(calls[0])
        assert goes_in_circles(view(history), done) == (length == 8)


def test_a_round_with_one_new_result_is_no_circle() -> None:
    history = History().start()
    rounds(history, 5, READ, WRITE)
    history.step_with(READ)
    history.ran(READ, "new")
    history.step_with(WRITE)
    history.ran(WRITE, "same")
    rounds(history, 4, READ, WRITE)
    history.step_with(READ)
    assert not goes_in_circles(view(history), 20)


def test_rounds_of_the_model_before_are_not_held_against_the_next_one() -> None:
    history = History().start()
    rounds(history, 6, READ, WRITE)
    history.chose("model-b", 1)
    rounds(history, 4, READ, WRITE)
    history.step_with(READ)
    assert not goes_in_circles(view(history), 20)


def test_another_call_after_ten_rounds_is_run() -> None:
    history = History().start()
    done = rounds(history, 10, READ, WRITE)
    history.step_with(call(seconds=9))
    assert not goes_in_circles(view(history), done)


def test_rounds_of_one_reply_are_never_held_against_the_model() -> None:
    history = History().start()
    calls = [call(f"call_{n}", seconds=n % 2) for n in range(20)]
    history.step_with(*calls)
    for made in calls:
        history.ran(made, "same")
    history.step_with(call("call_x", seconds=0))
    assert not goes_in_circles(view(history), 20)


def test_one_round_a_reply_is_a_circle_too() -> None:
    history = History().start()
    for turn in range(10):
        pair = [call(f"call_{turn}_{n}", seconds=n) for n in range(2)]
        history.step_with(*pair)
        for made in pair:
            history.ran(made, "same")
    history.step_with(call("call_x", seconds=0))
    assert goes_in_circles(view(history), 20)
