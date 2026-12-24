"""How a model's ties of things to subjects are read and scored."""

from tests.live.subject_people import DESIGN, JUDGE, NONE, Thing
from tests.live.subject_ties import Tie, question, score, ties_of


def thing(text: str, *truth: str) -> Thing:
    return Thing(text, frozenset(truth))


BOAT = [thing(f"Chat: boat {n}", "boat") for n in range(4)]
ASIDE = thing("Chat: a riddle", NONE)


def test_right_ties_under_any_name_are_right() -> None:
    found = score([Tie(each, "Moth") for each in BOAT] + [Tie(ASIDE, NONE)])
    assert (found.right, found.wrong, found.clutter, found.missing) == (5, 0, 0, 0)
    assert (found.pages, found.true_pages) == (1, 1)


def test_a_subject_split_in_two_counts_the_smaller_part_as_missing() -> None:
    ties = [Tie(BOAT[0], "Mooring")] + [Tie(each, "Moth") for each in BOAT[1:]]
    found = score(ties)
    assert (found.right, found.missing) == (3, 1)


def test_a_thing_on_another_subjects_page_is_wrong() -> None:
    flat = thing("Chat: the rent", "flat")
    found = score([Tie(each, "Moth") for each in [*BOAT, flat]])
    assert (found.right, found.wrong) == (4, 1)


def test_a_passing_question_on_a_page_is_clutter() -> None:
    found = score([Tie(each, "Moth") for each in [*BOAT, ASIDE]])
    assert (found.right, found.clutter) == (4, 1)


def test_a_subject_of_passing_questions_only_is_clutter() -> None:
    assert score([Tie(ASIDE, "Riddles")]).clutter == 1


def test_either_of_two_true_subjects_is_right() -> None:
    both = thing("Chat: the dog while we travel", "dog", "trip")
    dog = thing("Memory: the dog", "dog")
    assert score([Tie(dog, "Dog"), Tie(dog, "Dog"), Tie(both, "Dog")]).right == 3


def test_an_answer_reuses_a_subject_whatever_its_capitals() -> None:
    answer = {"ties": [{"line": 1, "subject": "the BOAT"}]}
    found = ties_of(BOAT[1:3], answer, [Tie(BOAT[0], "The boat")])
    assert [tie.subject for tie in found] == ["The boat", NONE]


def test_the_question_shows_each_subject_with_its_newest_things() -> None:
    more = [thing(f"Chat: boat {n}", "boat") for n in range(6)]
    asked = question([ASIDE], [Tie(each, "Moth") for each in more])
    assert "- Moth: Chat: boat 2 / Chat: boat 3 / Chat: boat 4" in asked
    assert "boat 1" not in asked
    assert asked.endswith("Today:\n1. Chat: a riddle")


def test_every_true_subject_comes_up_often_enough_for_a_page() -> None:
    for days in [*DESIGN.values(), *JUDGE.values()]:
        things = [each for day in days for each in day]
        perfect = [Tie(each, sorted(each.truth)[0]) for each in things]
        found = score(perfect)
        assert found.right == found.things
        assert found.true_pages == 3


def test_a_thing_whose_subject_was_not_given_is_missing() -> None:
    found = score([Tie(each, "Moth") for each in BOAT[1:]] + [Tie(BOAT[0], NONE)])
    assert (found.right, found.missing) == (3, 1)
