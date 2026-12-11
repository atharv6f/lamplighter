"""A session's mode in force: its newest change, else its first mode, else auto."""

from lamplighter.core.event_types import MODE_CHANGED
from lamplighter.core.mode_in_force import mode_in_force
from tests.link.made_events import SESSION, Log


def test_a_session_from_before_modes_runs_as_auto() -> None:
    log = Log()
    assert mode_in_force(SESSION, [log.started()], []) == "auto"
    assert mode_in_force(SESSION, [], []) == "auto"


def test_a_session_runs_in_the_mode_it_started_in() -> None:
    log = Log()
    assert mode_in_force(SESSION, [log.started(mode="ask")], []) == "ask"


def test_the_newest_change_wins_over_the_start_and_older_changes() -> None:
    log = Log()
    started = log.started(mode="ask")
    side = [log.mode("read_only", "ask"), log.mode("auto", "read_only")]
    assert mode_in_force(SESSION, [started], side) == "auto"
    assert mode_in_force(SESSION, [started], side[:1]) == "read_only"


def test_a_change_saved_before_the_session_began_holds() -> None:
    log = Log()
    side = [log.mode("read_only", None)]
    assert mode_in_force(SESSION, [], side) == "read_only"
    assert mode_in_force(SESSION, [log.started(mode="auto")], side) == "read_only"


def test_a_change_no_session_could_make_is_not_read() -> None:
    log = Log()
    started = log.started(mode="ask")
    other = Log(session="o" * 64)
    wrong = [
        log.mode("everything", "ask"),
        log.mode("auto", "ask", by="a stranger"),
        log.side(MODE_CHANGED, {"session": "o" * 64, "to": "auto", "by": "you"}),
        other.mode("auto", "ask"),
        log.mode("auto", "everything"),
    ]
    for change in wrong:
        assert mode_in_force(SESSION, [started], [change]) == "ask", change
    # An older change that reads is still the one in force.
    older = log.mode("read_only", "ask")
    assert mode_in_force(SESSION, [started], [older, *wrong]) == "read_only"


def test_a_start_with_a_mode_no_session_has_is_auto() -> None:
    log = Log()
    assert mode_in_force(SESSION, [log.started(mode="everything")], []) == "auto"
