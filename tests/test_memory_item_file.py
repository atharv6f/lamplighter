"""An item's file: the header's writer and reader, and every rule the reader holds."""

import dataclasses
import random

import pytest

from lamplighter.adapters.memory_files.item_file import ItemFile, parse, render
from lamplighter.ports import (
    MEMORY_STATUSES,
    MEMORY_TYPES,
    ByRun,
    ByYou,
    MemoryItem,
    fact_change,
    item_problem,
)
from tests.memory_kit import AT, LATER, YOU, by_command, item

EXAMPLE = """\
---
v: 1
id: "m-3f2a9c1e5b7d"
type: "user"
status: "active"
source: "you"
via: "remember"
tainted: false
kept_here: false
session_id: "s-7c1e"
reply_seq: 41
call_index: 0
quote: "I don't eat fish either, by the way"
created_at: "2026-11-28T10:04:12.311Z"
confirmed_at: "2026-11-28T10:04:12.311Z"
changed_at: "2026-11-28T10:04:12.311Z"
reason: "your_words"
---
Sam is vegetarian and does not eat fish.
"""

ID = "m-3f2a9c1e5b7d"
CHANGE = (
    '{"what":"changed","at":"2026-11-29T08:15:40.020Z",'
    '"by":{"who":"you","client":"made-up app"},'
    '"before":{"confirmed_at":"2026-11-28T10:04:12.311Z"},'
    '"after":{"confirmed_at":"2026-11-29T08:15:40.020Z"}}'
)


def with_change_line(text: str) -> str:
    return EXAMPLE.replace("---\nSam", f"change: {text}\n---\nSam")


def test_render_writes_the_header_in_the_order_of_the_fields() -> None:
    assert render(item(), ()) == EXAMPLE


def test_parse_reads_the_example_back() -> None:
    assert parse(EXAMPLE, ID) == ItemFile(item(), ())


@pytest.mark.parametrize("kept", [True, False])
def test_a_file_from_before_kept_here_had_its_name_is_read(kept: bool) -> None:
    now = item(kept_here=kept)
    earlier = fact_change(item(), item(confirmed_at=LATER), YOU)
    written = render(now, (earlier,))
    older = written.replace("\nkept_here: ", "\nprivate: ")
    assert older != written
    assert parse(older, ID) == ItemFile(now, (earlier,))


def test_changes_are_the_last_lines_of_the_header_oldest_first() -> None:
    confirmed = fact_change(item(), item(confirmed_at=LATER), YOU)
    assert render(item(), (confirmed,)) == with_change_line(CHANGE)
    made = fact_change(None, item(), ByRun("s-7c1e", "r-1"))
    both = render(item(), (made, confirmed))
    assert parse(both, ID) == ItemFile(item(), (made, confirmed))


def test_no_character_in_a_name_breaks_the_line_of_a_change() -> None:
    odd = fact_change(None, item(), ByYou('a\nb\u2028---\u0085c"d'))
    assert parse(render(item(), (odd,)), ID) == ItemFile(item(), (odd,))


def test_a_field_that_is_none_is_left_out_and_read_back_as_none() -> None:
    made = by_command("m-0c41aa9e27d3", "Sam keeps tax papers in the folder taxes.")
    text = render(made, ())
    assert "session_id" not in text and "quote" not in text and "replaces" not in text
    assert parse(text, made.id) == ItemFile(made, ())


def test_replaces_and_replaced_by_are_written_and_read() -> None:
    made = item(
        status="replaced",
        replaces="m-1a1a1a1a1a1a",
        replaced_by="m-2b2b2b2b2b2b",
        reason="replaced",
        changed_at=LATER,
    )
    assert 'replaces: "m-1a1a1a1a1a1a"\nreplaced_by: "m-2b2b2b2b2b2b"\n' in render(
        made, ()
    )
    assert parse(render(made, ()), ID) == ItemFile(made, ())


def test_a_quote_with_quote_marks_and_back_slashes_survives() -> None:
    made = item(quote='She said "no \\ never" to that')
    assert 'quote: "She said \\"no \\\\ never\\" to that"' in render(made, ())
    assert parse(render(made, ()), ID) == ItemFile(made, ())


def test_line_ends_around_the_body_are_taken_off() -> None:
    text = EXAMPLE.replace("---\nSam", "---\n\n\nSam") + "\n\n"
    assert parse(text, ID) == ItemFile(item(), ())
    assert parse(text.replace("\n", "\r\n"), ID) == ItemFile(item(), ())


def test_the_round_trip_holds_on_random_items() -> None:
    chance = random.Random(20261128)
    letters = 'abcxyz "\\éß漢字😀:-'
    for _ in range(300):
        made = _random_item(chance, letters)
        assert item_problem(made) is None, made
        assert parse(render(made, ()), made.id) == ItemFile(made, ())


def _random_item(chance: random.Random, letters: str) -> MemoryItem:
    def words(most: int) -> str:
        size = chance.randint(1, most)
        text = "".join(chance.choice(letters) for _ in range(size)).strip()
        return text or "x"

    status = chance.choice(MEMORY_STATUSES)
    from_call = chance.random() < 0.7
    made = item(
        item_id="m-" + "".join(chance.choice("0123456789abcdef") for _ in range(12)),
        text="" if status == "emptied" else words(300),
        status=status,
        type=chance.choice(MEMORY_TYPES),
        source=chance.choice(("you", "agent")),
        tainted=chance.random() < 0.5,
        kept_here=chance.random() < 0.5,
        quote=words(500) if status != "emptied" and chance.random() < 0.6 else None,
        replaces="m-1a1a1a1a1a1a" if chance.random() < 0.3 else None,
        replaced_by="m-2b2b2b2b2b2b" if status == "replaced" else None,
        reason=words(40),
    )
    if from_call:
        return dataclasses.replace(
            made,
            session_id="s-" + str(chance.randint(1, 999)),
            reply_seq=chance.randint(1, 10_000),
            call_index=chance.randint(0, 9),
        )
    return dataclasses.replace(
        made, via="command", session_id=None, reply_seq=None, call_index=None
    )


@pytest.mark.parametrize(
    ("text", "rule"),
    [
        (with_change_line("not JSON"), "bad change"),
        (with_change_line("[]"), "bad change"),
        (with_change_line("[" * 100_000), "bad change"),
        (with_change_line(CHANGE.replace("changed", "sold")), "bad change"),
        (with_change_line(CHANGE.replace("you", "someone")), "bad change"),
        ("", "no header"),
        ("v: 1\n---\nSam.\n", "no header"),
        ("---\nv: 1\nSam.\n", "header not closed"),
        (EXAMPLE.replace("v: 1\n", "v 1\n"), "bad line 2"),
        (EXAMPLE.replace("v: 1\n", "v: 1\nv: 1\n"), "key v twice"),
        (EXAMPLE.replace("v: 1\n", 'v: 1\ncolour: "red"\n'), "unknown key colour"),
        (EXAMPLE.replace("reply_seq: 41", "reply_seq: 4x"), "bad value for reply_seq"),
        (EXAMPLE.replace('"your_words"', '"your_words'), "bad value for reason"),
        (EXAMPLE.replace('"your_words"', '"your\\nwords"'), "bad value for reason"),
        (EXAMPLE.replace('"your_words"', '"your"words"'), "bad value for reason"),
        (EXAMPLE.replace("v: 1", "v: 2"), "bad v"),
        (EXAMPLE.replace('"m-3f2a9c1e5b7d"', '"m-3F2A9C1E5B7D"'), "bad id"),
        (EXAMPLE.replace('"user"', '"friend"'), "bad type"),
        (EXAMPLE.replace('"active"', '"sleeping"'), "bad status"),
        (EXAMPLE.replace('source: "you"', 'source: "them"'), "bad source"),
        (EXAMPLE.replace("tainted: false", 'tainted: "no"'), "bad tainted"),
        (EXAMPLE.replace("reply_seq: 41", 'reply_seq: "41"'), "bad reply_seq"),
        (EXAMPLE.replace("reply_seq: 41", "reply_seq: 0"), "bad reply_seq"),
        (
            EXAMPLE.replace(f'created_at: "{AT}"', 'created_at: "yesterday"'),
            "bad created_at",
        ),
        (EXAMPLE.replace("reply_seq: 41\n", ""), "bad reply_seq"),
        (EXAMPLE.replace('session_id: "s-7c1e"\n', ""), "bad session_id"),
        (EXAMPLE.replace('reason: "your_words"\n', ""), "missing reason"),
        (EXAMPLE.replace('status: "active"', 'status: "replaced"'), "bad replaced_by"),
        (EXAMPLE.replace("Sam is", "Sam\nis"), "bad text"),
        (EXAMPLE.replace("Sam is vegetarian and does not eat fish.", ""), "bad text"),
        (EXAMPLE.replace("Sam is vegetarian", "S" * 301), "bad text"),
    ],
)
def test_parse_names_the_first_rule_a_file_breaks(text: str, rule: str) -> None:
    assert parse(text, ID) == rule


def test_an_id_that_is_not_the_files_name_is_refused() -> None:
    assert parse(EXAMPLE, "m-000000000000") == "bad id"


def test_a_command_item_with_a_source_field_is_refused() -> None:
    made = by_command("m-0c41aa9e27d3", "Sam keeps tax papers in the folder taxes.")
    text = render(made, ()).replace(
        'via: "command"\n', 'via: "command"\nreply_seq: 3\n'
    )
    assert parse(text, made.id) == "bad reply_seq"


def test_a_hand_edit_that_breaks_no_header_rule_is_read() -> None:
    # A hand edit bypasses the gate: a tab in the text is the gate's to
    # refuse, never the reader's.
    text = EXAMPLE.replace("Sam is vegetarian", "Sam is\tvegetarian")
    read = parse(text, ID)
    assert isinstance(read, ItemFile)
    assert read.item.text == "Sam is\tvegetarian and does not eat fish."
