"""Whether a quote is in your words before a reply, and whether a call is tainted."""

from lamplighter.core.your_words import quote_found, tainted_at

WORDS = (
    (3, "By the way my dentist is now Dr Ahn."),
    (9, "I don't eat fish\neither, by the way"),
)


def test_a_quote_of_eight_characters_is_found() -> None:
    assert quote_found("dentist ", WORDS, 10) is False
    assert quote_found("dentist is", WORDS, 10)
    assert quote_found("Dr Ahn.", WORDS, 10) is False
    assert quote_found("now Dr Ahn", WORDS, 10)


def test_a_quote_of_seven_characters_is_not_found() -> None:
    assert quote_found("dentist", WORDS, 10) is False


def test_the_quote_is_compared_by_the_normal_form() -> None:
    assert quote_found("MY DENTIST IS NOW", WORDS, 10)
    assert quote_found("eat fish either", WORDS, 10)
    assert quote_found("eat   fish\teither", WORDS, 10)


def test_only_words_before_the_reply_count() -> None:
    assert quote_found("eat fish either", WORDS, 9) is False
    assert quote_found("eat fish either", WORDS, 10)
    assert quote_found("dentist is now", WORDS, 3) is False
    assert quote_found("dentist is now", WORDS, 4)


def test_a_quote_spread_over_two_messages_is_not_found() -> None:
    assert quote_found("Dr Ahn. I don't eat", WORDS, 10) is False


def test_no_quote_or_no_words_finds_nothing() -> None:
    assert quote_found(None, WORDS, 10) is False
    assert quote_found("dentist is now", (), 10) is False


def test_a_call_in_the_reply_after_the_taint_is_tainted() -> None:
    assert tainted_at(7, 8) is True
    assert tainted_at(7, 30) is True


def test_a_call_in_the_reply_that_holds_the_tainting_call_is_not() -> None:
    # The model wrote the reply with its calls before it read the result
    # that tainted the session, so the result's seq is after the reply's.
    assert tainted_at(8, 7) is False
    assert tainted_at(7, 7) is False
    assert tainted_at(None, 7) is False
