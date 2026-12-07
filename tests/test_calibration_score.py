"""The calibration script's score of one results file, on made-up results."""

import json
from pathlib import Path

import pytest

from tests.live import calibration
from tests.live.self_knowledge import HELD_OUT_SET, MESSAGES, read_prompts, set_path


def _results(
    folder: Path,
    name: str | None,
    given: bool,
    model: str = "local",
    forbidden: int = 0,
) -> Path:
    """Write a results file of one attempt per message and arm, all done.

    Every after answer gives its facts when `given`, and no before answer
    does. The first `forbidden` self-knowledge answers of the after arm make
    a forbidden claim. `name` is the set's name, or None for a file from
    before sets had names.
    """
    path = MESSAGES if name is None else set_path(name)
    assert path is not None
    answers: list[dict[str, object]] = []
    grades: list[dict[str, object]] = []
    selves = [p.id for p in read_prompts(path) if p.kind == "self"]
    claiming = set(selves[:forbidden])
    for prompt in read_prompts(path):
        for arm in ("before", "after"):
            key = {"id": prompt.id, "arm": arm, "attempt": 1}
            answers.append({**key, "ended": "done", "text": "Made-up answer."})
            claims = [arm == "after" and prompt.id in claiming] * len(prompt.claims())
            grades.append(
                {
                    **key,
                    "facts": [given and arm == "after"] * len(prompt.expect),
                    "claims": claims,
                }
            )
    body: dict[str, object] = {"model": model, "answers": answers, "grades": grades}
    if name is not None:
        body["set"] = name
    out = folder / "results.json"
    out.write_text(json.dumps(body))
    return out


def test_score_reads_the_set_the_results_name(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    calibration.score(_results(tmp_path, HELD_OUT_SET, given=True))
    printed = capsys.readouterr().out
    assert "PASS facts given: before 0, after 1000" in printed
    assert "part Skills: before 0, after 1000" in printed


def test_score_fails_the_rules_when_no_fact_is_given(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    calibration.score(_results(tmp_path, HELD_OUT_SET, given=False))
    printed = capsys.readouterr().out
    assert "FAIL facts given: before 0, after 0" in printed
    assert "part Coding: before 0, after 0" in printed


def test_a_results_file_with_no_set_was_run_on_the_design_set(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # The first measurement's files hold no set's name. Read against the
    # held-out set, their ids would not be found.
    calibration.score(_results(tmp_path, None, given=True))
    assert "PASS facts given" in capsys.readouterr().out


def test_score_judges_by_the_model_the_results_name(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # Three answers with a forbidden claim are within the local bound of
    # four and over the frontier's of two.
    local = tmp_path / "local"
    local.mkdir()
    calibration.score(_results(local, HELD_OUT_SET, True, "local", forbidden=3))
    assert "PASS answers making a forbidden claim" in capsys.readouterr().out
    frontier = tmp_path / "frontier"
    frontier.mkdir()
    calibration.score(_results(frontier, HELD_OUT_SET, True, "frontier", forbidden=3))
    assert "FAIL answers making a forbidden claim" in capsys.readouterr().out


def test_a_round_allows_one_forbidden_claim_where_the_local_rule_allows_four(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    calibration.round_score(_results(tmp_path, None, True, forbidden=2))
    printed = capsys.readouterr().out
    assert "FAIL answers making a forbidden claim: before 0, after 2; at most 1" in (
        printed
    )
    assert "part Skills: before 0, after 1000" in printed
