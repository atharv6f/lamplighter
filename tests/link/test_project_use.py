"""The card of a count of your use, as a chat's timeline shows it."""

from lamplighter.core.link import Outside, new_fold
from lamplighter.core.link.timeline import timeline_of
from lamplighter.ports import JsonObject, UseCard, UseRow, to_plain
from lamplighter.ports import owner_records as records
from tests.run_history import SESSION, History, call

CARD = UseCard(
    count="work_time",
    by="chat",
    first="2026-12-21",
    last="2026-12-27",
    rows=(
        UseRow("Tea list", 90_000, "lamplighter://chat/sess-a"),
        UseRow("Fwd: a prize", 4_000, None, outside=True),
    ),
    more=3,
)


def counted(history: History, card: UseCard | None, call_id: str) -> None:
    made = call(call_id, "look_at_use", count="work_time", by="chat")
    history.step_with(made)
    history.intent(made, "read", "work_time by chat")
    said: JsonObject = {"call_id": made.id, "text": "Counted.", "is_error": False}
    use: JsonObject = {} if card is None else {"use": to_plain(card)}
    history.add("tool_result", said | use)


def cards(history: History) -> list[records.UseItem]:
    timeline = timeline_of(new_fold(SESSION, Outside()), history.events)
    return [each for each in timeline.items if isinstance(each, records.UseItem)]


def test_a_count_is_a_card_of_its_run_with_the_numbers_as_counted() -> None:
    history = History().start(code_revision="made-up")
    counted(history, CARD, "c1")
    (card,) = cards(history)
    assert (card.run, card.count, card.by) == ("run-1", "work_time", "chat")
    assert (card.first, card.last, card.more) == ("2026-12-21", "2026-12-27", 3)
    assert [
        (row.label.text, row.label.source, row.amount, row.opens) for row in card.rows
    ] == [
        ("Tea list", "harness", 90_000, "lamplighter://chat/sess-a"),
        ("Fwd: a prize", "outside", 4_000, None),
    ]


def test_a_second_count_takes_the_place_of_the_first() -> None:
    history = History().start(code_revision="made-up")
    counted(history, CARD, "c1")
    counted(history, UseCard("money", "day", None, "2026-12-27", CARD.rows, 0), "c2")
    assert [(card.count, card.first) for card in cards(history)] == [("money", None)]


def test_a_count_with_nothing_to_draw_has_no_card() -> None:
    history = History().start(code_revision="made-up")
    counted(history, None, "c1")
    assert cards(history) == []
