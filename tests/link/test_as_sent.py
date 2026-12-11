"""The fields about now are filled as a record leaves the service, and only those."""

from dataclasses import replace

import pytest

from lamplighter.core.link import Now, Outside, as_sent, fold, new_fold, session_as_sent
from lamplighter.ports.owner_records import (
    ItemChange,
    SessionChange,
    SessionState,
)
from tests.link.made_events import SESSION, Log


def _session_change() -> SessionChange:
    [change] = fold(new_fold(SESSION, Outside()), Log().started()).changes
    assert isinstance(change, SessionChange)
    return change


@pytest.mark.parametrize("state", ["idle", "waiting", "working", "asking", "kept"])
def test_a_session_is_sent_with_its_state_now(state: SessionState) -> None:
    change = _session_change()
    sent = as_sent(change, Now(states={SESSION: state}))
    assert isinstance(sent, SessionChange)
    assert sent.session.state == state
    assert sent.session == session_as_sent(change.session, Now(states={SESSION: state}))


def test_nothing_but_the_state_changes() -> None:
    change = _session_change()
    sent = as_sent(change, Now(states={SESSION: "kept"}))
    assert isinstance(sent, SessionChange)
    assert replace(sent.session, state=change.session.state) == change.session


def test_a_session_whose_state_was_not_given_is_the_callers_mistake() -> None:
    with pytest.raises(KeyError):
        as_sent(_session_change(), Now(states={}))


def test_a_change_with_no_field_about_now_is_sent_as_it_is() -> None:
    log = Log()
    started = fold(new_fold(SESSION, Outside()), log.started()).fold
    [_, mark] = fold(started, log.mode("ask", "auto")).changes
    assert isinstance(mark, ItemChange)
    assert as_sent(mark, Now(states={})) is mark
