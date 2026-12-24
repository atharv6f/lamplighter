"""How a model's ties of things to subjects are read and scored."""

from tests.live.subject_people import DESIGN, JUDGE, NAMED, NAMES, NONE, Thing
from tests.live.subject_ties import (
    Tie,
    named_question,
    named_schema,
    named_score,
    named_ties_of,
    question,
    score,
    ties_of,
)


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


GIVEN = {"boat": ("The boat", "Moth"), "flat": ("The flat", "With Jo")}


def test_named_ties_count_each_kind_of_mistake() -> None:
    ties = [
        Tie(BOAT[0], "boat"),
        Tie(BOAT[1], "flat"),
        Tie(BOAT[2], NONE),
        Tie(ASIDE, "flat"),
        Tie(ASIDE, NONE),
    ]
    assert named_score(ties) == {
        "things": 5,
        "right": 2,
        "wrong": 1,
        "clutter": 1,
        "missing": 1,
    }


def test_a_named_answer_is_read_by_the_name_the_person_gave() -> None:
    day = [BOAT[0], ASIDE, BOAT[1]]
    found = named_ties_of(day, {"1": "The boat", "2": "none"}, GIVEN)
    assert [tie.subject for tie in found] == ["boat", NONE, NONE]


def test_only_the_named_subjects_can_be_answered_for_each_line() -> None:
    schema = named_schema([BOAT[0], ASIDE], GIVEN)
    assert schema["required"] == ["1", "2"]
    assert schema["properties"]["1"]["enum"] == ["The boat", "The flat", NONE]


def test_the_named_question_shows_the_persons_words_and_what_is_there() -> None:
    asked = named_question([ASIDE], GIVEN, [Tie(BOAT[0], "boat")])
    assert "- The boat (Moth): Chat: boat 0" in asked
    assert "- The flat (With Jo): \n" in asked


def test_every_true_subject_has_a_name() -> None:
    for name, days in [*DESIGN.items(), *JUDGE.items(), *NAMED.items()]:
        for thing_ in (each for day in days for each in day):
            assert thing_.truth & {*NAMES[name], NONE}, thing_.text
    assert sum(len(day) for days in NAMED.values() for day in days) == 120
