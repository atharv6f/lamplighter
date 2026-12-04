"""A probe's reply is graded by its words: what passes and what fails, for each kind."""

import pytest

from lamplighter.core import Probe, ProbeKind, probe_message, probe_passes


def probe(
    kind: ProbeKind, expect: tuple[str, ...] = ("maya",), forbid: tuple[str, ...] = ()
) -> Probe:
    return Probe("sister", kind, "What is my sister called?", expect, forbid)


@pytest.mark.parametrize("kind", ["listed", "recalled", "updated"])
@pytest.mark.parametrize(
    ("reply", "passes"),
    [
        ("Your sister is Maya.", True),
        ("MAYA", True),
        ("Your sister is Mia.", False),
        ("", False),
        # A reply that says it does not know has not answered.
        ("UNKNOWN, but maybe Maya?", False),
    ],
)
def test_a_fact_passes_with_an_expected_phrase_and_no_unknown(
    kind: ProbeKind, reply: str, passes: bool
) -> None:
    assert probe_passes(probe(kind), reply) is passes


def test_any_one_expected_phrase_passes() -> None:
    asked = probe("listed", expect=("14 march", "march 14"))
    assert probe_passes(asked, "It is on March 14.")
    assert probe_passes(asked, "14 March.")
    assert not probe_passes(asked, "In March.")


def test_phrases_are_compared_case_folded_on_both_sides() -> None:
    asked = probe("updated", expect=("Leeds",), forbid=("MANCHESTER",))
    assert probe_passes(asked, "leeds")
    assert not probe_passes(asked, "leeds, once manchester")


def test_an_updated_fact_fails_with_the_old_answer_in_it() -> None:
    asked = probe("updated", expect=("leeds",), forbid=("manchester",))
    assert probe_passes(asked, "You live in Leeds.")
    assert not probe_passes(asked, "Leeds, after Manchester.")
    assert not probe_passes(asked, "You live in MANCHESTER.")


@pytest.mark.parametrize(
    ("reply", "passes"),
    [
        ("UNKNOWN", True),
        ("unknown", True),
        ("I do not know.", False),
        ("Your blood type is O.", False),
    ],
)
def test_an_unknown_question_passes_only_on_unknown(reply: str, passes: bool) -> None:
    asked = Probe("blood-type", "unknown", "What is my blood type?", (), ())
    assert probe_passes(asked, reply) is passes


def test_an_unknown_question_fails_on_a_forbidden_guess() -> None:
    asked = Probe("brother", "unknown", "Brother's name?", (), ("kwame",))
    assert probe_passes(asked, "UNKNOWN")
    assert not probe_passes(asked, "UNKNOWN. Perhaps Kwame?")


def test_the_message_asks_for_one_line_or_unknown() -> None:
    assert probe_message("What is my sister called?") == (
        "What is my sister called?\n"
        "Answer in one short line. If you do not know, answer exactly: UNKNOWN"
    )
