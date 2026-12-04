"""The rules every check verdict keeps, and its round trip through saved JSON."""

import dataclasses
import hashlib

import pytest

from lamplighter.ports import (
    CLAIMS,
    CLAIMS_CHECK_HASH,
    MOST_EVIDENCE,
    MOST_EVIDENCE_CHARS,
    CheckVerdict,
    Evidence,
    from_stored,
    is_check_name,
    read_saved_json,
    saved_json,
    verdict_problems,
)

SCRIPT_HASH = "a" * 64


def claims(outcome: str = "pass") -> CheckVerdict:
    return CheckVerdict(
        outcome=outcome,  # type: ignore[arg-type]
        strength="necessary_only",
        measured="none",
        evidence=(Evidence("note", "The run changed nothing."),),
        check_id=CLAIMS,
        check_hash=CLAIMS_CHECK_HASH,
        tainted=False,
    )


def script(**changes: object) -> CheckVerdict:
    made = CheckVerdict(
        outcome="fail",
        strength="necessary_only",
        measured="none",
        evidence=(Evidence("output", "9 of 12 headings found"),),
        check_id="release-notes",
        check_hash=SCRIPT_HASH,
        tainted=False,
    )
    return dataclasses.replace(made, **changes)  # type: ignore[arg-type]


def test_a_claim_check_verdict_and_a_script_verdict_are_valid() -> None:
    assert verdict_problems(claims()) == []
    assert verdict_problems(script()) == []
    clean = script(strength="verifies", measured="clean", tainted=True)
    assert verdict_problems(clean) == []


def test_the_claims_hash_is_of_its_name_and_version() -> None:
    assert len(CLAIMS_CHECK_HASH) == 64
    assert (
        hashlib.sha256(b"lamplighter claims check 1").hexdigest() == CLAIMS_CHECK_HASH
    )


def test_a_verdict_with_no_evidence_is_refused() -> None:
    assert verdict_problems(script(evidence=()))


def test_more_than_fifty_items_of_evidence_are_refused() -> None:
    many = tuple(Evidence("note", f"item {n}") for n in range(MOST_EVIDENCE + 1))
    assert verdict_problems(script(evidence=many[:MOST_EVIDENCE])) == []
    assert verdict_problems(script(evidence=many))


def test_evidence_text_is_one_to_sixteen_thousand_characters() -> None:
    longest = Evidence("output", "x" * MOST_EVIDENCE_CHARS)
    assert verdict_problems(script(evidence=(longest,))) == []
    too_long = Evidence("output", "x" * (MOST_EVIDENCE_CHARS + 1))
    assert verdict_problems(script(evidence=(too_long,)))
    assert verdict_problems(script(evidence=(Evidence("output", ""),)))


@pytest.mark.parametrize(
    ("item", "valid"),
    [
        (Evidence("event", "the verdict before", "12"), True),
        (Evidence("event", "no seq"), False),
        (Evidence("event", "a seq of 0", "0"), False),
        (Evidence("event", "a seq that is a word", "twelve"), False),
        (Evidence("blob", "a file's bytes", "b" * 64), True),
        (Evidence("blob", "not a hash", "b" * 63), False),
        (Evidence("value", "an effect", "3"), True),
        (Evidence("value", "no effect"), True),
        (Evidence("value", "a bad effect", "-3"), False),
        (Evidence("note", "a note", "3"), False),
        (Evidence("output", "a line", "3"), False),
    ],
)
def test_each_kind_of_evidence_names_only_what_it_may(
    item: Evidence, valid: bool
) -> None:
    assert (verdict_problems(script(evidence=(item,))) == []) is valid


def test_a_hash_that_is_not_sixty_four_lowercase_hex_is_refused() -> None:
    assert verdict_problems(script(check_hash="A" * 64))
    assert verdict_problems(script(check_hash="a" * 63))


def test_the_claim_check_keeps_its_own_hash_strength_and_taint() -> None:
    assert verdict_problems(dataclasses.replace(claims(), check_hash=SCRIPT_HASH))
    assert verdict_problems(dataclasses.replace(claims(), measured="clean"))
    assert verdict_problems(dataclasses.replace(claims(), tainted=True))
    assert verdict_problems(script(check_hash=CLAIMS_CHECK_HASH))


def test_verifies_needs_clean_planted_cases() -> None:
    assert verdict_problems(script(strength="verifies", measured="none"))
    assert verdict_problems(script(strength="verifies", measured="missed"))


def test_a_check_id_is_claims_or_a_name_by_the_job_id_rule() -> None:
    assert verdict_problems(script(check_id="Release"))
    assert verdict_problems(script(check_id="../keys"))
    assert verdict_problems(script(check_id=""))
    assert is_check_name("release-notes")
    assert not is_check_name(CLAIMS)
    assert not is_check_name("9-lives")


def test_a_tests_check_is_named_by_its_repository_and_only_necessary() -> None:
    assert verdict_problems(script(check_id="tests:shop")) == []
    for wrong in ("tests:", "tests:Shop", "tests:shop/x", "test:shop"):
        assert verdict_problems(script(check_id=wrong)), wrong
    clean = script(check_id="tests:shop", strength="verifies", measured="clean")
    assert verdict_problems(clean) == [
        "a tests check is necessary only and not measured"
    ]
    missed = script(check_id="tests:shop", measured="missed")
    assert verdict_problems(missed) == [
        "a tests check is necessary only and not measured"
    ]


def test_an_outcome_that_is_not_one_of_three_is_refused() -> None:
    assert verdict_problems(script(outcome="maybe"))


def test_a_verdict_reads_back_unchanged_from_its_saved_json() -> None:
    for verdict in (claims(), script(tainted=True), claims("unknown")):
        plain = read_saved_json(saved_json(verdict))
        assert from_stored(CheckVerdict, plain) == verdict
