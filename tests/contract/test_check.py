"""The check port's promises, on the fake, the script check and the seeded one."""

import asyncio
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path

import pytest

from lamplighter.adapters import FakeCheck, HeldCheck
from lamplighter.ports import (
    MOST_WAKE_EVIDENCE_CHARS,
    Check,
    CheckRef,
    CheckVerdict,
    WakeAnswer,
    verdict_problems,
)
from tests.script_check_kit import folders_in, ref_of, result_of
from tests.sim.seeded_check import SeededCheck

# Passes a reply of "right", fails any other, and says why either way.
SCRIPT = b"""# reads: reply
case "$1" in
  *'"reply":"right"'*) echo "made-up: the reply is right"; exit 0 ;;
  *) echo "made-up: the reply is wrong"; exit 1 ;;
esac
"""
NAME = "made-up-check"
# Wakes the job only at one made-up time.
WAKE_SCRIPT = b"""case "$1" in
  *'"due_at":"2026-11-30T07:40:00.000Z"'*) echo "made-up: new notes"; exit 0 ;;
  *) echo "made-up: nothing new"; exit 1 ;;
esac
"""
WAKE_NAME = "made-up-wake"
NEW = "2026-11-30T07:40:00.000Z"
OLD = "2026-11-30T07:45:00.000Z"


@dataclass(frozen=True)
class Held:
    """A check that holds the script as `NAME` and the wake test, and their refs."""

    check: Check
    ref: CheckRef
    wake_ref: CheckRef


def _fake(root: Path) -> Held:
    del root
    ref = ref_of(NAME, SCRIPT)
    table = HeldCheck(ref.hash, {"right": "pass", "wrong": "fail"})
    wake_ref = ref_of(WAKE_NAME, WAKE_SCRIPT)
    wakes = HeldCheck(wake_ref.hash, {}, {NEW: "wake", OLD: "nothing_new"})
    return Held(FakeCheck({NAME: table, WAKE_NAME: wakes}), ref, wake_ref)


def _script(root: Path) -> Held:
    folders = folders_in(root)
    ref = folders.put(NAME, SCRIPT)
    return Held(folders.check(), ref, folders.put(WAKE_NAME, WAKE_SCRIPT))


def _seeded(root: Path) -> Held:
    del root
    ref, wake_ref = ref_of(NAME, SCRIPT), ref_of(WAKE_NAME, WAKE_SCRIPT)
    hashes = {NAME: ref.hash, WAKE_NAME: wake_ref.hash}
    check = SeededCheck(7, hashes, lambda result: result.session_id)
    return Held(check, ref, wake_ref)


# The checks that judge what they are given. The seeded check draws its
# verdicts instead, so the two tests of a script's own answers leave it out.
JUDGING: dict[str, Callable[[Path], Held]] = {"fake": _fake, "script": _script}
KINDS: dict[str, Callable[[Path], Held]] = {**JUDGING, "seeded": _seeded}


@pytest.fixture(params=list(KINDS.values()), ids=list(KINDS))
def held(request: pytest.FixtureRequest, tmp_path: Path) -> Held:
    return request.param(tmp_path)


@pytest.fixture(params=list(JUDGING.values()), ids=list(JUDGING))
def judging(request: pytest.FixtureRequest, tmp_path: Path) -> Held:
    return request.param(tmp_path)


def judge(held: Held, reply: str, ref: CheckRef | None = None) -> CheckVerdict:
    return asyncio.run(held.check.run(ref or held.ref, result_of(reply)))


def test_the_reply_decides_pass_or_fail(judging: Held) -> None:
    assert judge(judging, "right").outcome == "pass"
    assert judge(judging, "wrong").outcome == "fail"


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


def woken(held: Held, due_at: str, ref: CheckRef | None = None) -> WakeAnswer:
    return asyncio.run(held.check.wake(ref or held.wake_ref, "notes", due_at))


def test_a_wake_test_s_exit_decides_whether_the_job_runs(judging: Held) -> None:
    assert woken(judging, NEW).result == "wake"
    assert woken(judging, OLD).result == "nothing_new"


def test_the_same_occurrence_twice_wakes_the_same(held: Held) -> None:
    assert woken(held, NEW) == woken(held, NEW)
    assert woken(held, OLD) == woken(held, OLD)


def test_a_wake_test_that_is_not_there_or_changed_is_unclear(held: Held) -> None:
    gone = woken(held, OLD, replace(held.wake_ref, name="not-held"))
    assert gone == WakeAnswer("unclear", "The check not-held is not there.")
    changed = woken(held, OLD, replace(held.wake_ref, hash="0" * 64))
    assert changed == WakeAnswer(
        "unclear", "The check changed after this occurrence was claimed."
    )


def test_a_wake_test_s_evidence_is_one_short_line(held: Held) -> None:
    for due_at in (NEW, OLD):
        evidence = woken(held, due_at).evidence
        assert evidence and "\n" not in evidence
        assert len(evidence) <= MOST_WAKE_EVIDENCE_CHARS


@pytest.mark.parametrize(
    "ref", [CheckRef("claims", "0" * 64), CheckRef(WAKE_NAME, "not-a-hash")]
)
def test_a_wake_ref_that_names_no_check_is_a_bug(held: Held, ref: CheckRef) -> None:
    with pytest.raises(ValueError, match="names no check"):
        woken(held, NEW, ref)
