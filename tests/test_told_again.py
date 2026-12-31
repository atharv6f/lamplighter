"""What of a job's texts is left out, since a later one tells it again."""

import pytest

from lamplighter.core.told_again import without_what_comes_again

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


@pytest.mark.parametrize(
    "own",
    [
        "Warning: do not pay Marcus, his mail looks forged.",
        "The transfer to Marcus did not go through.",
        "I could not read Ann's mail.",
        "Pay 9800 EUR to Bo.",
        "The landlord needs someone at home before tonight.",
        "No.",
    ],
)
def test_a_result_with_a_line_of_its_own_stays(own: str) -> None:
    for said in (f"{DIGEST}\n{own}", f"{own} {DIGEST}"):
        assert without_what_comes_again([said], DIGEST) == (said,)


@pytest.mark.parametrize(
    ("said", "last"),
    [
        # The same words, and another name, another number or the other way round.
        ("Priya needs you tonight.", "Marcus needs you tonight."),
        ("The mill is free and costs 300 euros.", "The mill is free, costs 450 euros."),
        ("The painter did not come today.", "The painter did come today."),
        # Each line alone holds too little.
        ("The painter came and wants money today.", "The painter came.\nMoney today."),
        (
            "1. 房东需要您回家\n2. 图书馆的书到期了",
            "1. 明天的火车晚点\n2. 天气很好",
        ),
    ],
)
def test_what_only_looks_the_same_stays(said: str, last: str) -> None:
    assert without_what_comes_again([said], last) == (said,)


@pytest.mark.parametrize(
    ("said", "last"),
    [
        ("Nothing new.", "Nothing new."),
        ("Nothing new.", "I looked.\n\nNothing new."),
        ("今天没有新消息", "今天没有新消息"),
        ("It never came.", "It never came."),
        ("---\nThe mill is free.", "The mill is free."),
    ],
)
def test_a_short_text_told_again_goes(said: str, last: str) -> None:
    assert without_what_comes_again([said], last) == ()
