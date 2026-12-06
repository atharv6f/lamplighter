"""Compare hand labels with the grader's, and put hand labels in place in a sample.

Run from the repo with the results folder of the self-knowledge test:

    uv run python -m tests.live.calibration agree OUT LABELS
    uv run python -m tests.live.calibration merge OUT MODEL LABELS

LABELS is a JSON list of {"number", "facts", "claims"}, one per answer of
the blind answers file, written by hand without the grader's labels.
`agree` reads the frontier calibration's files and prints the share of
answers where every label agrees; an answer the grader did not grade
counts as a disagreement. `merge` reads MODEL's reading sample, replaces
the grader's labels with the hand ones inside it only, lists each answer
relabelled, and prints the rules again for that model's results.
"""

import json
import sys
from pathlib import Path
from typing import Any, cast

from tests.live.self_knowledge import (
    FRONTIER,
    LOCAL,
    Arm,
    Grade,
    Graded,
    read_prompts,
    verdicts,
)

type Key = tuple[str, str, int]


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


def merge(out: Path, model: str, labels: Path) -> None:
    """Print each answer relabelled, then the rules with the hand labels in place."""
    results = out / f"self-knowledge-{model}.json"
    hand = _keyed(out, f"{model}-sample", labels)
    graded = _grades(results)
    answers = {
        (a["id"], a["arm"], a["attempt"]): a["text"] for a in _read(results)["answers"]
    }
    prompts = {p.id: p for p in read_prompts()}
    for key, mine in sorted(hand.items()):
        if graded.get(key) != mine:
            print(f"relabelled {key}: grader {graded.get(key)}, hand {mine}")
    graded.update(hand)
    rows = [
        Graded(prompts[k[0]], cast(Arm, k[1]), k[2], answers[k], grade)
        for k, grade in graded.items()
    ]
    for verdict in verdicts(rows, FRONTIER if model == "frontier" else LOCAL):
        print(("PASS " if verdict.passed else "FAIL ") + verdict.line)


if __name__ == "__main__":
    if sys.argv[1] == "agree":
        agree(Path(sys.argv[2]), Path(sys.argv[3]))
    else:
        merge(Path(sys.argv[2]), sys.argv[3], Path(sys.argv[4]))
