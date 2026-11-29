"""The promises of the check port, run on the fake and on the script check."""

import asyncio
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path

import pytest

from lamplighter.adapters import FakeCheck, HeldCheck
from lamplighter.ports import Check, CheckRef, CheckVerdict, verdict_problems
from tests.script_check_kit import folders_in, ref_of, result_of

# Passes a reply of "right", fails any other, and says why either way.
SCRIPT = b"""# reads: reply
case "$1" in
  *'"reply":"right"'*) echo "made-up: the reply is right"; exit 0 ;;
  *) echo "made-up: the reply is wrong"; exit 1 ;;
esac
"""
NAME = "made-up-check"


@dataclass(frozen=True)
class Held:
    """A check that holds the script as `NAME`, and the ref to it."""

    check: Check
    ref: CheckRef


def _fake(root: Path) -> Held:
    del root
    ref = ref_of(NAME, SCRIPT)
    table = HeldCheck(ref.hash, {"right": "pass", "wrong": "fail"})
    return Held(FakeCheck({NAME: table}), ref)


def _script(root: Path) -> Held:
    folders = folders_in(root)
    return Held(folders.check(), folders.put(NAME, SCRIPT))


KINDS: dict[str, Callable[[Path], Held]] = {"fake": _fake, "script": _script}


@pytest.fixture(params=list(KINDS.values()), ids=list(KINDS))
def held(request: pytest.FixtureRequest, tmp_path: Path) -> Held:
    return request.param(tmp_path)


def judge(held: Held, reply: str, ref: CheckRef | None = None) -> CheckVerdict:
    return asyncio.run(held.check.run(ref or held.ref, result_of(reply)))


def test_the_reply_decides_pass_or_fail(held: Held) -> None:
    assert judge(held, "right").outcome == "pass"
    assert judge(held, "wrong").outcome == "fail"


def test_the_same_result_twice_gives_the_same_verdict(held: Held) -> None:
    assert judge(held, "right") == judge(held, "right")
    assert judge(held, "wrong") == judge(held, "wrong")


def test_a_check_that_is_not_there_is_unknown(held: Held) -> None:
    gone = replace(held.ref, name="not-held")
    verdict = judge(held, "right", gone)
    assert verdict.outcome == "unknown"
    assert verdict.evidence[0].text == "The check not-held is not there."


def test_a_check_whose_bytes_have_another_hash_is_unknown(held: Held) -> None:
    other = replace(held.ref, hash="0" * 64)
    verdict = judge(held, "right", other)
    assert verdict.outcome == "unknown"
    assert verdict.evidence[0].text == (
        "The check changed after this occurrence was claimed."
    )


def test_every_verdict_names_its_ref_and_keeps_the_rules(held: Held) -> None:
    refs = [
        held.ref,
        replace(held.ref, name="not-held"),
        replace(held.ref, hash="0" * 64),
    ]
    for ref in refs:
        for reply in ("right", "wrong"):
            verdict = judge(held, reply, ref)
            assert verdict_problems(verdict) == []
            assert (verdict.check_id, verdict.check_hash) == (ref.name, ref.hash)


@pytest.mark.parametrize(
    "ref",
    [
        CheckRef("claims", "0" * 64),
        CheckRef("Made-Up", "0" * 64),
        CheckRef("../made-up", "0" * 64),
        CheckRef(NAME, "not-a-hash"),
    ],
)
def test_a_ref_that_no_verdict_can_name_is_a_bug(held: Held, ref: CheckRef) -> None:
    with pytest.raises(ValueError, match="names no check"):
        judge(held, "right", ref)
