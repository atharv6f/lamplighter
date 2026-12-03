"""A run on a config taken out of use ends before its next model call or effect step."""

from lamplighter.core.day_tally import NONE_REACHED
from lamplighter.core.harness_texts import CONFIG_REVERTED_NOTICE
from lamplighter.core.next_move import (
    AnswerCall,
    CallModel,
    EndRun,
    Escalate,
    Move,
    RunCall,
    RunCheck,
    SettleEffect,
    Wait,
    next_move,
)
from lamplighter.core.run_view import RunView, view_of
from lamplighter.ports import TextPart
from tests.ladder_kit import LADDER
from tests.run_history import AT, PORTABLE, SPEC, TOOLS, History, call
from tests.test_next_move import REFUSED_ENDING, on_ladder
from tests.test_request_moves import UNTIL, waiting

REVERTED = frozenset({PORTABLE})
ENDED = EndRun("failed", "config_reverted", "notice", CONFIG_REVERTED_NOTICE)


def view(history: History) -> RunView:
    made = view_of(history.events)
    assert isinstance(made, RunView), made
    return made


def move(history: History, out_of_use: frozenset[str] = REVERTED) -> Move:
    return next_move(view(history), (), SPEC, TOOLS, AT, NONE_REACHED, out_of_use)


def asking() -> History:
    """A run whose next step is a model call."""
    history = History().start()
    history.request()
    return history


def calling() -> History:
    """A run whose next step runs a call to `wait`."""
    history = History().start()
    history.step_with(call("call_a"))
    return history


def cut_off(action_class: str) -> History:
    """A run whose call to `wait` has an intent of `action_class` and no result."""
    history = calling()
    history.intent(call("call_a"), action_class)
    return history


def test_the_run_saves_the_config_it_started_on() -> None:
    assert view(asking()).portable_config_id == PORTABLE
    other = History().start(portable_config_id="q" * 64)
    assert view(other).portable_config_id == "q" * 64


def test_a_run_on_a_config_out_of_use_ends_before_a_model_call() -> None:
    assert move(asking(), frozenset()) == CallModel()
    assert move(asking()) == ENDED


def test_a_run_on_a_config_out_of_use_ends_before_a_call_runs() -> None:
    assert isinstance(move(calling(), frozenset()), RunCall)
    assert move(calling()) == ENDED


def test_a_parked_run_on_a_config_out_of_use_ends() -> None:
    parked = waiting()
    assert move(parked, frozenset()) == Wait(view(parked).open_calls[0], UNTIL)
    assert move(parked) == ENDED


def test_a_change_begun_is_settled_first() -> None:
    assert isinstance(move(cut_off("irreversible")), SettleEffect)


def test_a_read_cut_off_is_not_run_again() -> None:
    assert isinstance(move(cut_off("read"), frozenset()), RunCall)
    assert move(cut_off("read")) == AnswerCall(
        view(cut_off("read")).open_calls[0], "interrupted"
    )


def test_a_config_still_in_use_goes_on() -> None:
    # A promotion leaves the config it replaced in use, so only the
    # configs named out of use end their runs.
    assert move(asking(), frozenset({"q" * 64})) == CallModel()


def test_a_revert_is_named_before_a_change_of_config() -> None:
    history = History().start(config_id="d" * 64)
    assert move(history) == ENDED


def test_a_reply_made_before_the_revert_still_ends_the_run_with_it() -> None:
    history = asking()
    history.reply(TextPart(text="Done."))
    assert isinstance(move(history), RunCheck)


def test_a_refusal_on_a_config_out_of_use_ends_the_run_and_moves_up_no_ladder() -> None:
    # Moving up is a model call, so the refusal ends the run as it stands.
    history = on_ladder()
    assert next_move(
        view(history), (), LADDER, TOOLS, AT, NONE_REACHED, frozenset()
    ) == Escalate("refused", REFUSED_ENDING)
    assert (
        next_move(view(history), (), LADDER, TOOLS, AT, NONE_REACHED, REVERTED)
        == REFUSED_ENDING
    )
