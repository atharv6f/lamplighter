"""The yes each kind of call takes: a press, a touch, or a touch on the Mac only."""

import dataclasses

import pytest

from lamplighter.core.kind_of_yes import AskedCall, YesNeeded, yes_needed
from lamplighter.ports import ActionClass

OWN_FILE = AskedCall("reversible_write", False, standing=False, tainted=False)
SENT = AskedCall("external_message", True, standing=False, tainted=False)
JOB = AskedCall("irreversible", False, standing=True, tainted=False)
CHANGES: tuple[ActionClass, ...] = (
    "reversible_write",
    "compensable",
    "irreversible",
    "external_message",
)


@pytest.mark.parametrize("action_class", CHANGES)
def test_a_change_others_see_takes_a_touch_even_when_it_can_be_undone(
    action_class: ActionClass,
) -> None:
    sent = dataclasses.replace(SENT, action_class=action_class)
    assert yes_needed(sent) == YesNeeded("others_see")
    # No word of its tool's lowers it.
    pressed = dataclasses.replace(sent, press_is_enough=True)
    assert yes_needed(pressed).reason == "others_see"


def test_a_change_only_you_see_takes_a_press_when_an_undo_puts_it_back() -> None:
    for tainted in (False, True):
        own = dataclasses.replace(OWN_FILE, tainted=tainted)
        assert yes_needed(own) == YesNeeded(None)
        made_up_for = dataclasses.replace(own, action_class="compensable")
        assert yes_needed(made_up_for) == YesNeeded(None)
        final = dataclasses.replace(own, action_class="irreversible")
        assert yes_needed(final) == YesNeeded("cannot_undo")


def test_outside_text_is_named_first() -> None:
    for call in (SENT, JOB):
        read = dataclasses.replace(call, tainted=True)
        assert yes_needed(read).reason == "outside_text"


def test_what_goes_on_working_later_is_said_yes_to_on_the_mac() -> None:
    assert yes_needed(JOB) == YesNeeded("standing_change", only_on_mac=True)
    tainted = dataclasses.replace(JOB, tainted=True)
    assert yes_needed(tainted) == YesNeeded("outside_text", only_on_mac=True)


def test_a_press_that_does_the_same_on_its_page_counts_only_with_no_outside_text() -> (
    None
):
    pause = dataclasses.replace(JOB, press_is_enough=True)
    assert yes_needed(pause) == YesNeeded(None)
    tainted = dataclasses.replace(pause, tainted=True)
    assert yes_needed(tainted) == YesNeeded("outside_text", only_on_mac=True)


def test_a_read_that_asks_takes_a_press_until_outside_text_was_read() -> None:
    search = AskedCall("read", True, standing=False, tainted=False)
    assert yes_needed(search) == YesNeeded(None)
    tainted = dataclasses.replace(search, tainted=True)
    assert yes_needed(tainted) == YesNeeded("outside_text")


def test_a_press_is_not_enough_after_outside_text() -> None:
    final = dataclasses.replace(
        OWN_FILE, action_class="irreversible", press_is_enough=True
    )
    assert yes_needed(final) == YesNeeded(None)
    tainted = dataclasses.replace(final, tainted=True)
    assert yes_needed(tainted) == YesNeeded("outside_text", only_on_mac=True)


def test_a_thing_that_only_reads_and_tells_you_takes_a_press_always() -> None:
    for tainted in (False, True):
        check = dataclasses.replace(JOB, only_tells=True, tainted=tainted)
        assert yes_needed(check) == YesNeeded(None)
