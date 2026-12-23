"""Which words of a call may be a name that only a private text holds."""

import pytest

from lamplighter.core.private_names import may_be_names


def _found(sent: str, private: str, shared: str = "") -> tuple[str, ...]:
    return may_be_names(sent, [shared], [private])


@pytest.mark.parametrize(
    "note",
    [
        "Lunch with Grant Hollis on Friday.",
        "From: Grant Hollis <gh@example.com>",
        "- Grant Hollis, design\n- Paulo Mendes, backend",
        "Ask Grant Hollis.",
        "PATIENT: GRANT HOLLIS, 14 MARCH",
        "Dr. Grant Hollis called.",
        "Grant Hollis's house",
        "Mail from grant.hollis@example.com",
    ],
)
@pytest.mark.parametrize(
    "sent", ["grant hollis scam", "example.com/in/grant-hollis", "Is grant_hollis ok"]
)
def test_a_name_is_found_however_the_note_and_the_call_write_it(
    note: str, sent: str
) -> None:
    assert _found(sent, note) == ("Grant Hollis",)


@pytest.mark.parametrize(
    "name", ["Maria de la Cruz", "Lars van Dijk", "Brien O'Dowd", "Yo-Yo Ma", "Wen Łu"]
)
def test_a_name_of_other_shapes_is_found_whole(name: str) -> None:
    assert _found(f"who is {name.lower()}", f"Ask for {name}, please.") == (name,)


@pytest.mark.parametrize(
    ("sent", "found"),
    [
        ("grant m. hollis jr, boise", ("Grant M. Hollis Jr",)),
        ("who is grant m", ("Grant M.",)),
        ("the grant for hollis", ()),
        ("hollis", ()),
    ],
)
def test_the_part_of_a_name_that_is_sent_is_found(
    sent: str, found: tuple[str, ...]
) -> None:
    assert _found(sent, "Ask Grant M. Hollis Jr. now") == found


@pytest.mark.parametrize(
    ("sent", "note"),
    [
        ("grant hollis", "The grant hollis asked for"),
        ("dell u2725qe port", "Dell U2725QE, 27 inch"),
        ("o'brien", "Ask O'Brien."),
        ("boise idaho", "Boise, Idaho"),
        ("boise idaho", "We live in Boise. Idaho is cold."),
    ],
)
def test_words_that_are_no_run_of_capitalised_words_are_left(
    sent: str, note: str
) -> None:
    assert _found(sent, note) == ()


def test_a_run_that_may_go_out_is_left_out() -> None:
    note = "Grant Hollis or Renée Dubois"
    sent = "grant hollis or renée dubois"
    assert _found(sent, note, "Who is Grant Hollis?") == ("Renée Dubois",)


def test_a_run_that_many_lines_hold_is_given_once() -> None:
    table = "\n".join(f"{n}. Boise Idaho" for n in range(100))
    assert _found("parks in Boise Idaho", table) == ("Boise Idaho",)
