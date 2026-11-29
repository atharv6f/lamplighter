"""Every result of a page fits the cap, whatever the page holds, and its parts join."""

import random

import pytest

from lamplighter.adapters.browser.page_parts import (
    MOST_KEPT_PARTS,
    TOO_LONG,
    DownloadText,
    PageInput,
    cut,
    first_result,
    fitted_notes,
    fitted_text,
    later_result,
)
from lamplighter.adapters.browser.result_text import SIGN_IN_VALUE

CAPS = (2_000, 12_000, 30_000)


def page(size: int, seed: int) -> PageInput:
    # Lines as long as the page cares to make them, a title and dialog
    # notes the page wrote, and every field typed to its limit.
    chance = random.Random(seed)
    lines = [
        f'- paragraph [ref=e{n}]: "{"w" * chance.randrange(0, size // 4 + 2)}"'
        for n in range(chance.randrange(1, 200))
    ]
    return PageInput(
        first="Followed e4 to https://shop.example/" + "p" * chance.randrange(0, 3_000),
        address="https://shop.example/" + "a" * chance.randrange(0, 3_000),
        title="t" * chance.randrange(0, size),
        notes=tuple(
            "n" * chance.randrange(0, size) for _ in range(chance.randrange(4))
        ),
        yaml="\n".join(lines),
        typed="y" * chance.randrange(0, size),
        network="Network since the last call: " + "h" * chance.randrange(0, size),
    )


@pytest.mark.parametrize("cap", CAPS)
@pytest.mark.parametrize("seed", range(40))
def test_every_part_with_its_lines_fits_the_cap(cap: int, seed: int) -> None:
    made = page(cap * 3, seed)
    fitted = first_result(cap, (), made)
    assert len(fitted.text) <= cap
    assert len(fitted.parts) <= MOST_KEPT_PARTS
    # A later part comes with a network line as long as its share allows.
    later = PageInput(
        first="",
        address=made.address,
        title=made.title,
        notes=(),
        yaml="",
        typed=made.typed,
        network="h" * cap,
    )
    for part in range(2, len(fitted.parts) + 1):
        assert len(later_result(cap, (), later, fitted.parts, part)) <= cap


def test_the_parts_join_to_the_whole_page() -> None:
    yaml = "\n".join(f'- paragraph [ref=e{n}]: "line {n}"' for n in range(5_000))
    made = PageInput("", "https://shop.example/", "Made-up", (), yaml, "", "")
    fitted = first_result(12_000, (), made)
    assert len(fitted.parts) > 1
    assert "".join(fitted.parts) == yaml


def test_a_page_longer_than_the_kept_parts_says_its_end_is_left_out() -> None:
    yaml = "x" * (2_000 * (MOST_KEPT_PARTS + 5))
    made = PageInput("", "https://shop.example/", "Made-up", (), yaml, "", "")
    fitted = first_result(2_000, (), made)
    assert len(fitted.parts) == MOST_KEPT_PARTS
    assert TOO_LONG in fitted.text
    assert len(fitted.text) <= 2_000


def test_sign_in_values_are_hidden_before_the_page_is_cut() -> None:
    # A short value hidden by a longer mark would make a part too long if
    # the page were cut first.
    value = "made-up-1"
    yaml = "\n".join(f"- text: {value} {value}" for _ in range(3_000))
    made = PageInput("", "https://shop.example/", value, (value,), yaml, "", "")
    fitted = first_result(2_000, {value}, made)
    assert value not in fitted.text
    assert SIGN_IN_VALUE in fitted.text
    assert all(value not in part for part in fitted.parts)
    assert len(fitted.text) <= 2_000


def test_a_cut_text_ends_with_a_mark_and_fits() -> None:
    assert cut("abcdef", 10) == "abcdef"
    assert cut("abcdef", 4) == "abc…"
    assert len(fitted_text(2_000, (), "z" * 5_000)) == 2_000


def test_a_download_is_fitted_into_what_the_other_notes_left() -> None:
    tab = "The page opened a tab, which was closed: Made-up (https://shop.example/a)"
    rows = "".join(f"made-up row {n}\n" for n in range(1_000))
    said = fitted_notes(
        2_000, (), (DownloadText('Downloaded "a.csv", 9 bytes', rows), tab)
    )
    assert said.startswith(tab + "\n")
    assert len(said) <= 400
    shown = int(said.split("so only its first ")[1].split(" ")[0])
    assert said.endswith(rows[:shown])


def test_a_whole_download_fits_and_one_with_no_room_is_counted() -> None:
    small = DownloadText('Downloaded "a.csv", 4 bytes', "a,b\n")
    big = DownloadText('Downloaded "b.csv", 9 bytes', "x" * 5_000)
    said = fitted_notes(2_000, (), (small, *[big] * 10))
    assert said.startswith('Downloaded "a.csv", 4 bytes:\na,b\n')
    assert said.endswith(" more downloaded files were not shown.")
    assert len(said) <= 400


def test_a_value_in_a_download_is_hidden_before_it_is_cut() -> None:
    value = "made-up-1234"
    text = "x" * 200 + value * 50
    said = fitted_notes(2_000, (value,), (DownloadText('Downloaded "a.csv"', text),))
    assert "made-" not in said and SIGN_IN_VALUE in said
