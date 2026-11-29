"""The file store's keyword ranking: its words, and BM25 written by hand."""

import math

import pytest

from lamplighter.adapters.memory_files.ranking import rank, scores, words
from tests.memory_kit import item

SISTER = item("m-000000000001", "Sam's sister is called Maya")
CAT = item("m-000000000002", "Sam's cat is called Pixel")
RUNS = item("m-000000000003", "Sam runs on Tuesday")


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Sam's sister", ["sam", "s", "sister"]),
        ("tax papers", ["tax", "paper"]),
        ("glass", ["glass"]),
        ("invoices/2026", ["invoice", "2026"]),
        ("bus", ["bus"]),
        ("CAFÉ Ｓａｍ", ["café", "sam"]),
        ("Straße", ["strasse"]),
        ("snake_case words", ["snake_case", "word"]),
        ("", []),
        ("?! ...", []),
    ],
)
def test_words(text: str, expected: list[str]) -> None:
    assert words(text) == expected


def test_the_worked_case_scores_as_the_design_says() -> None:
    got = scores("sister name", (SISTER, CAT, RUNS))
    assert set(got) == {SISTER.id}
    assert round(got[SISTER.id], 3) == 0.933
    idf = math.log(1 + 2.5 / 1.5)
    assert round(idf, 3) == 0.981


def test_rank_gives_the_items_with_a_score_best_first() -> None:
    assert rank("sister name", (SISTER, CAT, RUNS), 5) == (SISTER,)
    assert rank("cat called", (SISTER, CAT, RUNS), 5) == (CAT, SISTER)


def test_ties_are_broken_by_id() -> None:
    first = item("m-00000000000a", "Sam likes green tea")
    second = item("m-00000000000b", "Sam likes green tea")
    assert rank("tea", (second, first), 5) == (first, second)


def test_rank_gives_at_most_k() -> None:
    assert len(rank("sam", (SISTER, CAT, RUNS), 2)) == 2
    assert len(rank("sam", (SISTER, CAT, RUNS), 1)) == 1


def test_a_word_in_every_item_still_scores_a_little() -> None:
    got = scores("sam", (SISTER, CAT, RUNS))
    assert set(got) == {SISTER.id, CAT.id, RUNS.id}
    assert all(score > 0 for score in got.values())
    # The shortest item holds the word most densely, so it is first.
    assert rank("sam", (SISTER, CAT, RUNS), 3)[0] == RUNS


def test_an_empty_query_or_one_with_no_words_gives_nothing() -> None:
    assert rank("", (SISTER, CAT, RUNS), 5) == ()
    assert rank("?!", (SISTER, CAT, RUNS), 5) == ()
    assert rank("sister", (), 5) == ()


def test_only_the_text_is_ranked_never_the_quote() -> None:
    quoted = item("m-000000000009", "Sam owns a bicycle", quote="my sister gave it")
    assert rank("sister", (quoted,), 5) == ()


def test_a_word_twice_in_the_query_counts_once() -> None:
    assert scores("sister sister", (SISTER, CAT)) == scores("sister", (SISTER, CAT))
