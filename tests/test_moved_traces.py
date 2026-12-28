"""What the trace store holds of a chat after it gets a name or a folder."""

import asyncio
from collections.abc import Sequence

from lamplighter.core.trace_projector import SPANS_PER_EXPORT
from lamplighter.ports import (
    SESSION_ATTRIBUTE,
    Failure,
    TracePlace,
)
from tests.span_checks import log_spans
from tests.two_chats import A, B, TwoChats


def at(session: str, title: str = "Hello.", folder: str = "Chats") -> set[TracePlace]:
    return {TracePlace(session, title, folder)}


def test_each_chat_is_filed_apart_with_every_turn_of_it() -> None:
    world = TwoChats()
    world.turn(A, "run-2")
    world.send()

    assert world.places() == {A: at(A), B: at(B)}
    assert world.all_held()


def test_a_name_and_then_a_folder_move_every_turn_and_no_other_chat() -> None:
    world = TwoChats()
    world.turn(A, "run-2")
    world.send()

    world.name(A, name="Lisbon")
    world.send()
    assert world.places() == {A: at(A, "Lisbon"), B: at(B)}
    assert world.all_held()

    world.name(A, folder="f-1")
    world.send()
    assert world.places() == {A: at(A, "Lisbon", "Travel"), B: at(B)}
    assert world.all_held()


def test_a_helper_is_filed_with_its_chat_and_moves_with_it() -> None:
    world = TwoChats()
    child = world.helper(A, "run-1")
    world.send()
    assert world.places() == {A: at(A), child: at(A), B: at(B)}

    world.name(A, folder="f-1")
    world.send()
    assert world.places()[child] == at(A, folder="Travel")
    assert world.all_held()


def test_a_turn_under_way_when_the_chat_moves_ends_up_whole_at_the_new_place() -> None:
    world = TwoChats()
    run = world.begun(A, "run-2")
    run.answered()
    world.send()
    world.name(A, folder="f-1")
    world.send()
    run.end()
    world.send()

    assert world.places()[A] == at(A, folder="Travel")
    assert world.all_held()


def test_a_folder_s_new_name_moves_a_chat_filed_in_it_once_more() -> None:
    world = TwoChats()
    world.name(A, folder="f-1")
    world.send()
    world.folders.names["f-1"] = "Trips"
    # As a rename of the folder saves it: filed in the folder it is in.
    world.name(A, folder="f-1")
    world.send()

    assert world.places() == {A: at(A, folder="Trips"), B: at(B)}
    assert world.all_held()


def test_a_reset_leaves_what_is_held_where_it_belongs() -> None:
    world = TwoChats()
    world.send()
    first = {span.span_id for span in world.sink.store.held}
    asyncio.run(world.cursor.reset())
    world.send()

    assert {span.span_id for span in world.sink.store.held} == first
    assert world.places() == {A: at(A), B: at(B)}


def test_after_a_reset_a_chat_held_at_an_old_place_is_sent_to_its_own() -> None:
    world = TwoChats()
    world.turn(A, "run-2")
    old = TracePlace(A, "its id alone", "the one project")
    spans = [made.span for made in log_spans(world.log.events)]
    mine = [s for s in spans if s.attributes[SESSION_ATTRIBUTE] == A]
    asyncio.run(world.sink.store.export(mine, old))
    # One event a pass, so the chat's place is known before any span is whole.
    world.send(world.new_projector(per_pass=1))

    assert world.places() == {A: at(A), B: at(B)}
    assert world.all_held()


def test_a_kill_between_the_clearing_and_the_sending_loses_nothing() -> None:
    world = TwoChats()
    world.send()
    world.name(A, folder="f-1")
    world.show_the_log()
    world.sink.fail_on = {world.sink.exports + 1}
    assert isinstance(asyncio.run(world.projector.run_pass()), Failure)
    assert A not in world.places()

    world.sink.fail_on = set()
    world.send(world.new_projector())
    assert world.places()[A] == at(A, folder="Travel")
    assert world.all_held()


def test_a_projector_that_is_behind_takes_nothing_from_one_that_is_ahead() -> None:
    world = TwoChats()
    world.send()
    world.name(A, folder="f-1")
    behind = world.new_projector()
    # The one behind has read the move when the other does all of it, and more.
    world.turn(A, "run-2")

    async def ahead(number: int) -> None:
        world.sink.before = None
        await world.projector.run_pass()

    world.sink.before = ahead
    world.send(behind)
    assert world.places()[A] == at(A, folder="Travel")
    assert world.all_held()


def test_a_long_chat_goes_in_several_exports() -> None:
    world = TwoChats()
    for number in range(2, 40):
        world.turn(A, f"run-{number}")
    world.send()
    world.sink.calls.clear()
    world.name(A, name="Lisbon")
    world.send()

    sizes = _exported(world.sink.calls)
    assert len(sizes) > 1
    assert max(sizes) == SPANS_PER_EXPORT
    assert world.all_held()


def _exported(calls: Sequence[str]) -> list[int]:
    return [int(call.split()[1]) for call in calls if call.startswith("sink.export")]


def test_a_chat_filed_before_it_began_waits_for_its_first_event() -> None:
    world = TwoChats()
    world.name("sess-c", name="Lisbon", folder="f-1")
    world.send()
    world.turn("sess-c", "run-1")
    world.send()

    assert world.places()["sess-c"] == at("sess-c", "Lisbon", "Travel")


def test_a_chat_deleted_and_brought_back_is_whole_at_its_own_place_again() -> None:
    world = TwoChats()
    child = world.helper(A, "run-1")
    world.name(A, folder="f-1")
    world.send()
    world.delete(A)
    world.send()
    # The helper's own session stays in the log, and still nothing of it is sent.
    assert world.places() == {B: at(B)}

    world.bring_back(A)
    world.send()
    travel = at(A, folder="Travel")
    assert world.places() == {A: travel, child: travel, B: at(B)}
    assert world.all_held()


def test_a_chat_with_a_copy_of_a_call_leaves_the_helper_with_its_own_chat() -> None:
    world = TwoChats()
    child = world.helper(A, "run-1")
    world.copy_of_call(B, "run-1", child)
    world.send()
    world.name(B, folder="f-1")
    world.send()
    travel = at(B, folder="Travel")
    assert world.places() == {A: at(A), child: at(A), B: travel}
    assert world.all_held()


def test_a_helper_deleted_with_its_chat_and_back_is_whole_with_it() -> None:
    world = TwoChats()
    child = world.helper(A, "run-1")
    world.send()
    world.delete(A)
    world.delete(child)
    world.send()
    assert world.places() == {B: at(B)}

    world.bring_back(A)
    world.bring_back(child)
    world.send()
    assert world.places() == {A: at(A), child: at(A), B: at(B)}
    assert world.all_held()


def test_a_reset_sends_nothing_of_a_deleted_chat_nor_of_its_helper() -> None:
    world = TwoChats()
    world.helper(A, "run-1")
    world.send()
    world.delete(A)
    world.send()
    asyncio.run(world.cursor.reset())
    world.send()
    assert world.places() == {B: at(B)}


def test_a_helper_that_is_named_or_filed_moves_nothing() -> None:
    world = TwoChats()
    child = world.helper(A, "run-1")
    world.send()
    world.name(child, name="A name of its own", folder="f-1")
    world.send()
    assert world.places() == {A: at(A), child: at(A), B: at(B)}
    assert world.all_held()


def test_what_was_sent_of_a_deleted_chat_s_helper_alone_is_taken_out() -> None:
    world = TwoChats()
    child = world.helper(A, "run-1")
    world.delete(A)
    # As it was filed before helpers were filed with their chat.
    alone = TracePlace(chat_id=child, title="Hello.", folder="Chats")
    old = [
        made.span
        for made in log_spans(world.log.events)
        if made.span.attributes[SESSION_ATTRIBUTE] == child
    ]
    assert asyncio.run(world.sink.export(old, alone)) is None
    world.send()
    assert world.places() == {B: at(B)}
