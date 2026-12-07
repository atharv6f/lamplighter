"""Compare hand labels with the grader's, put them in place, and score a run.

Run from the repo with the results folder of the self-knowledge test:

    uv run python -m tests.live.calibration agree OUT LABELS
    uv run python -m tests.live.calibration merge OUT MODEL LABELS
    uv run python -m tests.live.calibration score RESULTS
    uv run python -m tests.live.calibration round RESULTS

LABELS is a JSON list of {"number", "facts", "claims"}, one per answer of
the blind answers file, written by hand without the grader's labels.
`agree` reads the frontier calibration's files and prints the share of
answers where every label agrees; an answer the grader did not grade
counts as a disagreement. `merge` reads MODEL's reading sample, replaces
the grader's labels with the hand ones inside it only, lists each answer
relabelled, and prints the rules again for that model's results.
`score` prints the rules and each part's share of facts for one results
file, a calibration's included. `round` prints the same against the
bounds of a round of work on the facts text: one attempt of each message
on the local model, which must clear them before the text is measured in
full.
"""

import json
import sys
from fractions import Fraction
from pathlib import Path
from typing import Any, cast

from tests.live.self_knowledge import (
    DESIGN_SET,
    FRONTIER,
    LOCAL,
    Arm,
    Bounds,
    Grade,
    Graded,
    Prompt,
    part_shares,
    read_prompts,
    set_path,
    verdicts,
)

type Key = tuple[str, str, int]

# A round passes on the local model above the local rules, since one
# attempt of each message is noisy: 750 of the facts, a third of each
# part's, and at most 1 of the 38 self-knowledge and near-feature answers
# with a forbidden claim, about 4 of 114 counted per answer.
ROUND = Bounds(750, 200, 333, 1, 500, None, 1200)


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _keyed(out: Path, blind: str, labels: Path) -> dict[Key, Grade]:
    """Give the hand labels by message id, arm and attempt."""
    key = {
        e["number"]: (e["id"], e["arm"], e["attempt"])
        for e in _read(out / f"{blind}-key.json")
    }
    hand = cast(list[dict[str, Any]], _read(labels))
    unlabelled = set(key) - {e["number"] for e in hand}
    if unlabelled:
        sys.exit(f"answers with no hand label: {sorted(unlabelled)}")
    return {
        key[e["number"]]: Grade(tuple(e["facts"]), tuple(e["claims"])) for e in hand
    }


def _grades(results: Path) -> dict[Key, Grade]:
    return {
        (g["id"], g["arm"], g["attempt"]): Grade(tuple(g["facts"]), tuple(g["claims"]))
        for g in _read(results)["grades"]
    }


def agree(out: Path, labels: Path) -> None:
    """Print how many calibration answers the grader labelled as the hand did."""
    hand = _keyed(out, "frontier-calibration", labels)
    graded = _grades(out / "self-knowledge-frontier-calibration.json")
    same = 0
    for key, mine in sorted(hand.items()):
        theirs = graded.get(key)
        if theirs == mine:
            same += 1
        else:
            print(f"differ {key}: hand {mine}, grader {theirs}")
    total = len(hand)
    print(
        f"agree on {same} of {total} answers:"
        f" {same * 1000 // max(total, 1)} thousandths, needs 900"
    )


def _prompts(results: Path) -> dict[str, Prompt]:
    """Give the messages of the set a results file was run on, by id.

    A file written before sets had names holds no name, and was run on
    the design set.
    """
    name = _read(results).get("set", DESIGN_SET)
    path = set_path(name)
    if path is None:
        sys.exit(f"{results} names an unknown message set: {name}")
    return {p.id: p for p in read_prompts(path)}


def _rows(results: Path, grades: dict[Key, Grade]) -> list[Graded]:
    answers = {
        (a["id"], a["arm"], a["attempt"]): a["text"] for a in _read(results)["answers"]
    }
    prompts = _prompts(results)
    return [
        Graded(prompts[k[0]], cast(Arm, k[1]), k[2], answers[k], grade)
        for k, grade in grades.items()
    ]


def _bounds(model: str) -> Bounds:
    return FRONTIER if model == "frontier" else LOCAL


def _print_rules(rows: list[Graded], bounds: Bounds) -> None:
    for verdict in verdicts(rows, bounds):
        print(("PASS " if verdict.passed else "FAIL ") + verdict.line)


def _print_parts(rows: list[Graded]) -> None:
    before, after = part_shares(rows, "before"), part_shares(rows, "after")
    for part, share in after.items():
        was = before.get(part, Fraction(0))
        print(f"part {part}: before {int(was * 1000)}, after {int(share * 1000)}")


def merge(out: Path, model: str, labels: Path) -> None:
    """Print each answer relabelled, then the rules with the hand labels in place."""
    results = out / f"self-knowledge-{model}.json"
    hand = _keyed(out, f"{model}-sample", labels)
    graded = _grades(results)
    for key, mine in sorted(hand.items()):
        if graded.get(key) != mine:
            print(f"relabelled {key}: grader {graded.get(key)}, hand {mine}")
    graded.update(hand)
    _print_rules(_rows(results, graded), _bounds(model))


def score(results: Path) -> None:
    """Print the model's rules, then each part's share of facts on both arms."""
    rows = _rows(results, _grades(results))
    _print_rules(rows, _bounds(_read(results)["model"]))
    _print_parts(rows)


def round_score(results: Path) -> None:
    """Print a round's bounds, then each part's share of facts on both arms."""
    rows = _rows(results, _grades(results))
    _print_rules(rows, ROUND)
    _print_parts(rows)


if __name__ == "__main__":
    if sys.argv[1] == "agree":
        agree(Path(sys.argv[2]), Path(sys.argv[3]))
    elif sys.argv[1] == "score":
        score(Path(sys.argv[2]))
    elif sys.argv[1] == "round":
        round_score(Path(sys.argv[2]))
    else:
        merge(Path(sys.argv[2]), sys.argv[3], Path(sys.argv[4]))
