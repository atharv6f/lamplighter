"""Text marked for the owner link: each character the contract's rule names is shown."""

import unicodedata

import pytest

from lamplighter.core.link import marked_longer, marked_up_to_limit
from lamplighter.core.link.marked_text import _is_unseen, marked  # pyright: ignore[reportPrivateUsage]
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import TEXT_CHARS
from lamplighter.ports.owner_records import BlobRef

_WHOLE = BlobRef(id="9" * 64, bytes=99_000)


def test_text_of_letters_marks_and_plain_spaces_has_nothing_unseen() -> None:
    assert marked("Tea at four, à la crème. 茶", "you") == records.MarkedText(
        text="Tea at four, à la crème. 茶", source="you", unseen=(), cut=False
    )


@pytest.mark.parametrize(
    ("character", "name"),
    [
        ("​", "ZERO WIDTH SPACE"),
        ("‮", "RIGHT-TO-LEFT OVERRIDE"),
        ("\x1b", "U+001B"),
        # White space other than the plain space.
        ("\n", "U+000A"),
        ("\t", "U+0009"),
        (" ", "NO-BREAK SPACE"),
        # A default-ignorable filler and a variation selector, which show
        # nothing though they are not format characters.
        ("ㅤ", "HANGUL FILLER"),
        ("️", "VARIATION SELECTOR-16"),
        # Private use, and a code point no character has yet.
        ("", "U+E000"),
        ("\U000e0fff", "U+E0FFF"),
    ],
)
def test_each_character_the_rule_names_is_marked_where_it_is(
    character: str, name: str
) -> None:
    text = f"ab{character}c{character}"
    found = marked(text, "outside")
    assert found.unseen == (
        records.Unseen(start=2, end=3, name=name),
        records.Unseen(start=4, end=5, name=name),
    )
    assert (found.text, found.source, found.cut) == (text, "outside", False)


def test_a_text_as_long_as_the_limit_is_sent_whole() -> None:
    found = marked_up_to_limit("a" * TEXT_CHARS, "outside", _WHOLE)
    assert (len(found.text), found.cut, found.whole) == (TEXT_CHARS, False, None)


def test_a_longer_text_is_cut_and_names_where_all_of_it_is() -> None:
    text = "a" * (TEXT_CHARS - 1) + "\t\t"
    found = marked_up_to_limit(text, "outside", _WHOLE)
    assert (found.text, found.source) == (text[:TEXT_CHARS], "outside")
    assert (found.cut, found.whole) == (True, _WHOLE)
    assert [mark.start for mark in found.unseen] == [TEXT_CHARS - 1]


def test_a_growing_text_marked_piece_by_piece_is_marked_as_if_whole() -> None:
    # Unseen characters on both sides of each cut, and past the limit.
    whole = ("Made\tup\u200b line\n" * 1_300)[: TEXT_CHARS + 40]
    assert len(whole) == TEXT_CHARS + 40
    # Small pieces over the start, big ones over the whole and past the cut.
    for text, size in (
        (whole[:300], 1),
        (whole[:300], 7),
        (whole, 997),
        (whole, 4_000),
    ):
        held = marked_up_to_limit("", "model", None)
        for end in range(0, len(text) + size, size):
            held = marked_longer(held, text[:end])
            assert held == marked_up_to_limit(text[:end], "model", None), (size, end)


def test_a_text_that_does_not_begin_with_the_last_is_marked_afresh() -> None:
    held = marked_longer(marked("Made up\tfirst.", "model"), "Other\ttext.")
    assert held == marked("Other\ttext.", "model")


def test_each_character_is_judged_once_however_often_it_comes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # A store's first reading marks every text of every session, and the
    # rule took about a microsecond for each character of them.
    looked_up: list[str] = []
    real = unicodedata.category

    def counted(character: str) -> str:
        looked_up.append(character)
        return real(character)

    _is_unseen.cache_clear()  # pyright: ignore[reportPrivateUsage]
    monkeypatch.setattr(unicodedata, "category", counted)
    text = "made-up words\t" * 50
    found = marked(text, "you")
    marked(text, "harness")
    _is_unseen.cache_clear()  # pyright: ignore[reportPrivateUsage]
    assert len(found.unseen) == 50
    # White space, the tab and the plain space, is judged before its
    # category is asked.
    assert sorted(looked_up) == sorted(set("made-upwords"))
