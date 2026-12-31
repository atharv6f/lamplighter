"""What of a job's texts is left out, since a later one tells it again."""

import pytest

from lamplighter.core.told_again import is_told_again, without_what_comes_again

DIGEST = """Three mails need you today.
- Priya asks whether Thursday at 15:00 suits the painter.
- The library wants the atlas back by January 9.
- Marcus sent the budget for the garden, 240 euros in all."""
REWORDED = """You have three mails that need you today:
1. **Priya** asks whether Thursday at 15:00 suits the painter.
2. **The library** wants the atlas back by January 9.
3. **Marcus** sent the garden budget, 240 euros in total."""
SHORT = "Three mails need you: Priya, the library and Marcus."


def test_a_result_told_three_times_is_told_once_and_the_last_counts() -> None:
    assert without_what_comes_again([DIGEST, REWORDED], DIGEST) == ()
    assert without_what_comes_again([DIGEST], REWORDED) == ()


@pytest.mark.parametrize("last", ["Done.", SHORT, "The digest is above."])
def test_a_result_stays_when_only_less_comes_after_it(last: str) -> None:
    assert without_what_comes_again([DIGEST], last) == (DIGEST,)


def test_a_result_in_other_words_is_told_once() -> None:
    first = """Two mails in the last day:
    - Ember Supply: order confirmation (KS-20918); the shelves ship on Monday.
    - Priya: she confirms the boat is yours from Saturday, key under the blue pot.
    The reply is saved as a draft, saying you will fetch it, not sent, as asked."""
    again = """Two mails from the last day:
    - Ember Supply: order confirmed (number KS-20918), shipping Monday, shelves.
    - Priya: she confirms you can have the boat from Saturday, key under the blue pot.
    Draft reply to Priya is saved, not sent: "I'll come and fetch the boat." """
    assert without_what_comes_again([first], again) == ()


def test_the_newest_of_two_results_stays_before_a_done() -> None:
    assert without_what_comes_again([DIGEST, REWORDED], "Done.") == (REWORDED,)


def test_what_no_later_text_tells_stays_in_its_order() -> None:
    first, second = "I read the made-up notes.", "The shop is shut."
    said = [first, DIGEST, second]
    assert without_what_comes_again(said, DIGEST) == (first, second)


def test_a_result_told_again_in_two_later_texts_is_left_out() -> None:
    head, tail = DIGEST.rsplit("\n", 1)
    assert without_what_comes_again([DIGEST, head], tail) == (head,)


def test_a_short_text_goes_only_when_the_same_words_stand_alone_again() -> None:
    assert is_told_again("Nothing new.", "Nothing new.")
    assert is_told_again("Nothing new.", "I looked.\n\nNothing new.")
    # An answer, not a repeat, though the later text has its words too.
    assert not is_told_again("Yes, Thursday.", "Thursday suits, yes, says Priya.")
