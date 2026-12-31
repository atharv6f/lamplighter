"""The exact texts a signing key signs, which the Mac app reads by their first line."""

from lamplighter.core.signed_texts import (
    act_text,
    always_text,
    enrolment_text,
    question_text,
    read_only_text,
)

AT = "2026-12-18T10:00:00.000Z"


def test_an_act_s_text_is_the_confirmation_line_then_the_challenge() -> None:
    assert act_text("ch-1", "rule.remove", "ab12", AT) == (
        "Lamplighter confirmation\nch-1\nrule.remove\nab12\n" + AT
    )


def test_a_question_s_text_is_the_confirmation_line_then_the_yes() -> None:
    assert question_text("q-1", "cd34", AT) == (
        "Lamplighter confirmation\nq-1\nyes\ncd34\n" + AT
    )


def test_an_always_names_the_command_and_is_no_plain_yes() -> None:
    text = always_text("q-1", "cd34", AT, ("sips", "*"))
    assert text == (
        "Lamplighter confirmation\nq-1\nyes, and always: sips *\ncd34\n" + AT
    )


def test_a_yes_only_to_read_is_no_plain_yes() -> None:
    assert read_only_text("q-1", "cd34", AT) == (
        "Lamplighter confirmation\nq-1\nyes, only to read\ncd34\n" + AT
    )


def test_a_key_s_try_has_a_first_line_of_its_own() -> None:
    assert enrolment_text("en-1", "ef56", AT) == (
        "Lamplighter key enrolment\nen-1\nef56\n" + AT
    )


def test_no_text_ends_with_a_newline() -> None:
    texts = (act_text("a", "b", "c", AT), question_text("a", "b", AT))
    assert not any(
        text.endswith("\n") for text in (*texts, enrolment_text("a", "b", AT))
    )
