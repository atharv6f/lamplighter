"""The state sweep's copies of the Mac app's screen fixtures hold only what
the service could send, and script every read or every press."""

import json
from pathlib import Path
from typing import Any, cast

from lamplighter.ports import owner_records as r
from scripts.state_sweep import FIXTURES, STATES, swept, write_copies
from tests.owner_link.test_app_fixtures import fixture_problems


def test_every_state_copy_holds_only_what_the_service_could_send(
    tmp_path: Path,
) -> None:
    count = write_copies(FIXTURES, tmp_path)
    assert count == len(STATES) * len(list((FIXTURES / "screens").glob("*.json")))
    problems: list[str] = []
    for path in sorted(tmp_path.rglob("*.json")):
        fixture = cast(dict[str, Any], json.loads(path.read_text()))
        problems += [
            f"{path.relative_to(tmp_path)}: {p}" for p in fixture_problems(fixture)
        ]
    assert problems == []


def _fixture() -> dict[str, Any]:
    return {
        "screen": "Memory",
        "reads": [{"method": "memory.list", "answer": {"result": {}}}],
        "acts": [{"method": "memory.add", "answer": {"result": {}}}],
    }


def test_loading_answers_no_read_and_comes_before_the_fixtures_own() -> None:
    reads = swept(_fixture(), "loading")["reads"]
    reads_in_contract = {name for name, row in r.CALLS.items() if row.kind == "read"}
    assert {read["method"] for read in reads[:-1]} == reads_in_contract
    assert all(read["answer"] == "never" for read in reads[:-1])
    assert reads[-1]["method"] == "memory.list"


def test_a_failed_read_is_refused_as_not_ready() -> None:
    first = swept(_fixture(), "read_failed")["reads"][0]
    assert first["answer"]["error"]["reason"] == "not_ready"


def test_every_press_is_refused_three_times_before_the_fixtures_own() -> None:
    acts = swept(_fixture(), "act_refused")["acts"]
    acts_in_contract = [name for name, row in r.CALLS.items() if row.kind == "act"]
    assert len(acts) == 3 * len(acts_in_contract) + 1
    assert all(act["answer"]["error"]["reason"] == "fixed_rule" for act in acts[:-1])
    assert acts[-1]["method"] == "memory.add"
