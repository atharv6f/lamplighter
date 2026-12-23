"""Which lines are read for names, and which names a call would send."""

import pytest

from lamplighter.core.private_detail import PrivateDetail
from lamplighter.core.private_names import names_sent, passages_to_read

NOTE = "Lunch with Grant Hollis on Friday."
SENT = "grant hollis email scam"


def _names(people: list[str], passages: list[str], sent: str) -> list[str]:
    found = names_sent(people, passages, sent, [])
    assert all(each.kind == "name" for each in found)
    return [each.text for each in found]


def test_only_the_lines_that_share_two_neighbouring_words_are_read() -> None:
    private = [f"Buy milk.\n{NOTE}\nGrant paid.", "Ask Hollis about the grant."]
    assert passages_to_read(SENT, [], private) == (NOTE,)


@pytest.mark.parametrize("sent", ["linkedin.com/in/grant-hollis", "GRANT  HOLLIS"])
def test_the_words_are_shared_however_they_are_written(sent: str) -> None:
    assert passages_to_read(sent, [], [NOTE]) == (NOTE,)


def test_two_words_that_may_go_out_are_no_reason_to_read_a_line() -> None:
    assert passages_to_read(SENT, ["Who is Grant Hollis?"], [NOTE]) == ()
    both = "Grant Hollis or Renée Dubois"
    assert passages_to_read(both, [NOTE], ["Renée Dubois rang."]) != ()


def test_two_words_in_small_letters_are_no_reason_to_read_a_line() -> None:
    assert passages_to_read("the best of the year", [], ["one of the few"]) == ()
    # One of a name's words may be small.
    assert passages_to_read("van Dijk prints", [], ["Ask Ann van Dijk."]) != ()


def test_few_lines_are_read_for_words_that_many_lines_hold() -> None:
    table = "\n".join(f"{n}, Boise Idaho" for n in range(1_000))
    assert len(passages_to_read("parks in Boise Idaho", [], [table])) == 5


def test_only_the_words_around_a_name_are_read_in_a_long_line() -> None:
    line = f"{'Salt. ' * 9_000}{NOTE}{' Salt.' * 9_000}"
    (passage,) = passages_to_read(SENT, [], [line])
    assert NOTE in passage and len(passage) < 500


@pytest.mark.parametrize(
    ("sent", "found"),
    [
        (SENT, ["Grant Hollis"]),
        ("grant m. hollis jr, boise", ["Grant M. Hollis Jr"]),
        ("who is grant m", ["Grant M."]),
        ("the grant for hollis", []),
        ("hollis", []),
    ],
)
def test_the_part_of_a_name_that_is_sent_is_found(sent: str, found: list[str]) -> None:
    people = ["Grant Hollis", "Grant M. Hollis Jr", "Grant"]
    assert _names(people, [], sent) == found


@pytest.mark.parametrize(
    "header",
    [
        "From: Grant Hollis <gh@example.com>",
        '"Grant Hollis" <gh@example.com>',
        "To: a@example.com, Grant Hollis <gh@example.com>",
    ],
)
def test_the_name_in_a_mail_s_header_needs_no_finder(header: str) -> None:
    assert _names([], [header], SENT) == ["Grant Hollis"]


def test_a_name_that_may_go_out_is_not_found() -> None:
    typed = ["Who is Grant Hollis?"]
    assert names_sent(["Grant Hollis"], [], SENT, typed) == ()
    longer = names_sent(["Grant Hollis Dubois"], [], "Grant Hollis Dubois", typed)
    assert longer == (PrivateDetail("name", "Grant Hollis Dubois"),)
