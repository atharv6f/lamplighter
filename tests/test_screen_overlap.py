"""A carrier overlaps an older one by its lines, a window, or its whole text."""

from lamplighter.core.screen_overlap import BENCH_PLACE, Overlap, Placed

WORDS = [
    "apple",
    "birch",
    "cedar",
    "daisy",
    "ember",
    "fern",
    "grove",
    "heath",
    "iris",
    "juniper",
    "kelp",
    "larch",
    "maple",
    "nettle",
    "oak",
    "pine",
]


def made_up_line(number: int) -> str:
    # Distinct numbers give distinct lines, with no digit in them, since
    # digits are folded away before lines are compared.
    picked = [WORDS[(number >> (4 * place)) % 16] for place in range(4)]
    return "a made-up note on the garden: " + " ".join(picked)


def made_up_log(first: int, count: int) -> str:
    return "\n".join(made_up_line(number) for number in range(first, first + count))


def one_long_line(first: int, count: int) -> str:
    # One line, so its long line is itself and only the window and text
    # rules can find a part of it.
    return " ".join(made_up_line(number) for number in range(first, first + count))


def overlaps(older: list[Placed], newer: Placed) -> bool:
    return Overlap([*older, newer]).overlaps(newer)


def test_a_log_read_again_with_more_lines_overlaps_the_first_read() -> None:
    assert overlaps([Placed(0, made_up_log(0, 10))], Placed(1, made_up_log(0, 12)))


def test_more_than_half_of_the_long_lines_seen_before_overlaps() -> None:
    older = Placed(0, made_up_log(0, 3))
    three_of_five = made_up_log(0, 3) + "\n" + made_up_log(100, 2)
    two_of_four = made_up_log(1, 2) + "\n" + made_up_log(100, 2)
    assert overlaps([older], Placed(1, three_of_five))
    assert not overlaps([older], Placed(1, two_of_four))


def test_lines_that_differ_only_by_a_number_are_alike() -> None:
    # Three of four lines are seen once their numbers are folded, and
    # neither text holds the other.
    def pump(name: str, minutes: int, hour: int) -> str:
        return f"The {name} pump ran for {minutes} minutes at {hour}:15 on the lawn."

    names = ["north", "south", "east"]
    older = [pump(name, 10 + at, 8 + at) for at, name in enumerate(names)]
    newer = [pump(name, 25 + at, 18 + at) for at, name in enumerate(names)]
    older_text = "\n".join([*older, made_up_line(1)])
    newer_text = "\n".join([*newer, made_up_line(2)])
    assert overlaps([Placed(0, older_text)], Placed(1, newer_text))


def test_a_text_that_holds_an_older_window_whole_overlaps() -> None:
    text = one_long_line(0, 100)
    assert len(text) > 5_000
    held = Placed(1, "a fresh start. " + text[1_500:3_500] + " a fresh end.")
    short_of_it = Placed(1, "a fresh start. " + text[1_600:3_400] + " a fresh end.")
    assert overlaps([Placed(0, text)], held)
    assert not overlaps([Placed(0, text)], short_of_it)


def test_a_part_of_an_older_text_overlaps_though_it_shares_no_whole_line() -> None:
    text = one_long_line(0, 100)
    part = Placed(1, text[2_010:2_310])
    assert overlaps([Placed(0, text)], part)


def test_an_empty_or_short_older_text_does_not_make_every_text_overlap() -> None:
    older = [Placed(0, ""), Placed(1, "ok"), Placed(2, " \n ")]
    assert not overlaps(older, Placed(3, made_up_log(0, 3) + "\nok"))


def test_a_short_text_that_is_an_older_one_overlaps() -> None:
    assert overlaps([Placed(0, "Done at 10:02.")], Placed(1, "done at 11:47."))


def test_only_an_older_carrier_counts() -> None:
    # The older text is held by the newer one, then holds the newer one.
    for newer_text, older_text in [
        (made_up_log(0, 12), made_up_log(0, 10)),
        (made_up_log(0, 10), made_up_log(0, 12)),
    ]:
        older = Placed(0, older_text)
        overlap = Overlap([older, Placed(1, newer_text)])
        assert not overlap.overlaps(older)


def test_a_bench_carrier_is_older_than_every_real_one() -> None:
    real = Placed(0, made_up_log(0, 4))
    bench = Placed(BENCH_PLACE, made_up_log(0, 4))
    assert overlaps([bench], real)


def test_a_text_that_holds_the_joining_character_is_matched_in_one_text() -> None:
    joined = Placed(2, "a\x00b")
    assert overlaps([Placed(0, "x a\x00b y")], joined)
    assert not overlaps([Placed(0, "left a"), Placed(1, "b right")], joined)
