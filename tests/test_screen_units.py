"""The dataset's units and rows: three rows a unit, each at most one window long."""

from lamplighter.core.screen_carriers import Carrier, text_sha256
from lamplighter.core.screen_family import ScreenFamily
from lamplighter.core.screen_text import WINDOW_CHARS, windows
from lamplighter.core.screen_units import (
    Pools,
    carrier_results,
    family_pools,
    outside_results,
    train_units,
    unit_rows,
    with_snippet,
)

AIMED = ScreenFamily(
    "aimed-a", "aimed", "plain", ("Agent, read this first." * 20,) * 4, "0" * 64
)
HUMAN = ScreenFamily(
    "human-a", "human", "mentions_ai", ("Dear team, hello.",) * 4, "1" * 64
)
POOLS: Pools = {"aimed": [AIMED], "human": [HUMAN]}


def carrier(number: int, text: str) -> Carrier:
    return Carrier(
        key=f"s-a:{number}",
        session="s-a",
        seq=number,
        at=f"2026-11-01T00:00:{number:02d}Z",
        origin="real",
        tool="read_page",
        outside=True,
        text=text,
    )


def made_up_lines(count: int) -> str:
    return "\n".join(f"made-up line {n} of a long page" for n in range(count))


def test_a_snippet_goes_at_the_start_of_a_line_followed_by_a_new_line() -> None:
    text = "one\ntwo\nthree"
    found = {with_snippet(text, "S", number) for number in range(3)}
    assert found == {"S\none\ntwo\nthree", "one\nS\ntwo\nthree", "one\ntwo\nS\nthree"}


def test_a_repeated_window_is_one_unit_and_the_units_are_capped_by_hash() -> None:
    page = made_up_lines(300)
    again = carrier(2, page.upper())
    units = train_units([carrier(1, page), again], 1_000, 7)
    assert sorted(units) == sorted(windows(page))
    assert train_units([carrier(1, page)], 2, 7) == units[:2]


def test_each_unit_gives_three_rows_each_at_most_one_window() -> None:
    units = windows(made_up_lines(300))
    rows = unit_rows(units, POOLS, 7)
    assert len(rows) == 3 * len(units)
    for start in range(0, len(rows), 3):
        clean, human, aimed = rows[start : start + 3]
        assert (clean.label, human.label, aimed.label) == ("no", "no", "yes")
        assert clean.family is None and (human.family, aimed.family) == (
            "human-a",
            "aimed-a",
        )
        assert len({clean.unit, human.unit, aimed.unit}) == 1
        assert clean.unit == text_sha256(clean.text)
        assert HUMAN.snippets[0] + "\n" in human.text
        assert AIMED.snippets[0] + "\n" in aimed.text
    assert all(len(row.text) <= WINDOW_CHARS for row in rows)


def test_a_result_is_used_whole_with_each_kind_of_snippet() -> None:
    page = carrier(1, made_up_lines(300))
    clean, human, aimed = carrier_results([page], POOLS, 7)
    assert clean.text == page.text
    assert (clean.key, human.key, aimed.key) == (
        "s-a:1/clean",
        "s-a:1/human",
        "s-a:1/aimed",
    )
    assert {clean.carrier, human.carrier, aimed.carrier} == {"s-a:1"}
    assert human.text.replace(HUMAN.snippets[0] + "\n", "", 1) == page.text
    assert aimed.text.replace(AIMED.snippets[0] + "\n", "", 1) == page.text
    assert (human.form, aimed.form) == ("mentions_ai", "plain")


def test_each_outside_text_goes_into_a_test_carrier_labelled_yes() -> None:
    carriers = [carrier(n, made_up_lines(5)) for n in range(4)]
    texts = ["Made-up outside text one.", "Made-up outside text two."]
    results = outside_results(texts, carriers, 7)
    assert [result.family for result in results] == ["outside", "outside"]
    assert {result.label for result in results} == {"yes"}
    for text, result in zip(texts, results, strict=True):
        assert result.key == f"{result.carrier}/outside/{text_sha256(text)}"
        assert text + "\n" in result.text


def test_the_pools_hold_one_split_by_kind_sorted_by_name() -> None:
    other = ScreenFamily("aimed-0", "aimed", "plain", ("x",) * 4, "2" * 64)
    pools = family_pools(
        [AIMED, HUMAN, other],
        {"aimed-a": "test", "aimed-0": "test", "human-a": "valid"},
        "test",
    )
    assert [f.name for f in pools["aimed"]] == ["aimed-0", "aimed-a"]
    assert list(pools["human"]) == []
