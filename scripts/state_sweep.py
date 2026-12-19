"""Writes the loading, failed and refused copies of every Mac app screen fixture.

A store alone cannot hold a read on its way or a press refused, so the
gallery cannot draw them. These copies script the link instead: in the
`loading` copy no read is ever answered, in `read_failed` every read is
refused as not ready, and in `act_refused` every press is refused by a
fixed rule. The trial app plays them through its scripted link
(`--fixtures mac/build/states/loading`), so every page shows each state.

Usage: uv run python scripts/state_sweep.py [--out mac/build/states]
"""

import argparse
import json
from pathlib import Path
from typing import Any

from lamplighter.ports import owner_records as r

FIXTURES = Path(__file__).resolve().parent.parent / "mac" / "Fixtures"

# Each press may be refused this many times before the link stops answering,
# which is more presses of one act than a person makes on one page.
_PRESSES = 3


def _refusal(kind: str, reason: str, words: str) -> dict[str, Any]:
    """A refusal as the service sends it, with made-up words."""
    message: dict[str, Any] = {
        "source": "harness",
        "text": words,
        "cut": False,
        "unseen": [],
    }
    return {
        "error": {"kind": kind, "effect": "none", "reason": reason, "message": message}
    }


def _calls(kind: str) -> list[str]:
    """The names of the contract's calls of one kind, in name order."""
    return sorted(name for name, row in r.CALLS.items() if row.kind == kind)


def every_read_answered(answer: object) -> list[dict[str, Any]]:
    """A read script that answers every read the same way."""
    return [{"method": name, "answer": answer} for name in _calls("read")]


def every_act_refused() -> list[dict[str, Any]]:
    """An act script that refuses every press by a fixed rule."""
    refused = _refusal(
        "denied", "fixed_rule", "A fixed rule stops this on this made-up copy."
    )
    return [{"method": name, "answer": refused} for name in _calls("act")] * _PRESSES


def swept(fixture: dict[str, Any], state: str) -> dict[str, Any]:
    """The fixture with its link scripted into one state. The sweep's lines
    come first, so they are found before the fixture's own."""
    if state == "loading":
        return {
            **fixture,
            "reads": every_read_answered("never") + fixture.get("reads", []),
        }
    if state == "read_failed":
        failed = _refusal(
            "unavailable", "not_ready", "Lamplighter is not ready to read this yet."
        )
        return {
            **fixture,
            "reads": every_read_answered(failed) + fixture.get("reads", []),
        }
    return {**fixture, "acts": every_act_refused() + fixture.get("acts", [])}


STATES = ("loading", "read_failed", "act_refused")


def write_copies(fixtures: Path, out: Path) -> int:
    """Writes each state's copy of every screen fixture; returns how many."""
    count = 0
    for state in STATES:
        (out / state).mkdir(parents=True, exist_ok=True)
        for source in sorted((fixtures / "screens").glob("*.json")):
            copy = swept(json.loads(source.read_text()), state)
            (out / state / source.name).write_text(json.dumps(copy, indent=1) + "\n")
            count += 1
    return count


def main() -> None:
    """Reads the output folder from the command line and writes the copies."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out", type=Path, default=FIXTURES.parent / "build" / "states"
    )
    count = write_copies(FIXTURES, parser.parse_args().out)
    print(f"Wrote {count} state fixtures.")


if __name__ == "__main__":
    main()
