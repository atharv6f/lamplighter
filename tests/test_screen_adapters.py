"""`screen adapters`: each kept adapter, its test and its newest decision."""

import argparse
import asyncio
import dataclasses
import hashlib
import io
import json
import os
from pathlib import Path

from lamplighter.adapters.in_memory import InMemoryLedger
from lamplighter.app.screen_adapters import (
    KeptAdapter,
    kept_adapters,
    print_adapters,
    print_adapters_json,
)
from lamplighter.app.screen_commands import add_screen_parts, screen_command
from lamplighter.app.single_instance import lock_store
from lamplighter.ports import Failure, LedgerRow, SettingsFile, SplitName
from tests.ledger_kit import decision, plan, run_set, start
from tests.test_screen_commands import made_up_parts
from tests.test_screen_rows import JOB, fitted, screen_test

ADAPTER = "2" * 64
OTHER = "5" * 64
BASE = "1" * 64
SCREEN_ON = f"""
[screen]
enabled = true
adapter_sha256 = "{ADAPTER}"
"""


def keep(home: Path, adapter: str, manifest: object) -> None:
    folder = home / "adapters" / adapter
    (folder / "adapter").mkdir(parents=True)
    (folder / "manifest.json").write_text(json.dumps(manifest))


def side(path: Path, text: str) -> SettingsFile:
    path.write_text(text)
    return SettingsFile(str(path), hashlib.sha256(text.encode()).hexdigest())


def decided(
    experiment: str,
    candidate: SettingsFile,
    outcome: str,
    held_out_uses: int = 1,
    split: SplitName = "held_out",
    baseline: SettingsFile | None = None,
) -> list[LedgerRow]:
    planned = plan(experiment, split)
    planned = dataclasses.replace(
        planned,
        body=dataclasses.replace(
            planned.body,
            candidate=candidate,
            baseline=baseline or planned.body.baseline,
        ),
    )
    made = decision(experiment, held_out_uses)
    made = dataclasses.replace(
        made,
        body=dataclasses.replace(
            made.body, decision={**made.body.decision, "outcome": outcome}
        ),
    )
    sides = [
        row(experiment, s, planned.body.split)
        for s in ("baseline", "candidate")
        for row in (start, run_set)
    ]
    return [planned, *sides, made]


def listed(home: Path, rows: list[LedgerRow]) -> tuple[KeptAdapter, ...]:
    ledger = InMemoryLedger()
    for row in rows:
        assert asyncio.run(ledger.append(row)) is None, row
    found = asyncio.run(kept_adapters(home, ledger))
    assert isinstance(found, tuple)
    return found


def test_each_adapter_is_listed_with_its_manifest_in_hash_order(
    tmp_path: Path,
) -> None:
    home = tmp_path / "screen"
    keep(home, OTHER, {"base": BASE, "job": "j", "dataset": "d", "stale": True})
    keep(home, ADAPTER, {"base": BASE, "job": JOB, "dataset": "3" * 64})
    # Left by a kill part way through a forget: no adapter.
    (home / "adapters" / f"{OTHER[:-1]}6.tmp").mkdir()
    found = listed(home, [])
    assert found == (
        KeptAdapter(ADAPTER, BASE, JOB, "3" * 64, False, None, None),
        KeptAdapter(OTHER, BASE, "j", "d", True, None, None),
    )


def test_the_order_is_the_hashes_whatever_the_folder_s_order(tmp_path: Path) -> None:
    home = tmp_path / "screen"
    hashes = [digit * 64 for digit in "9876543210abcdef"]
    for adapter in hashes:
        keep(home, adapter, {})
    assert [k.adapter for k in listed(home, [])] == sorted(hashes)


def test_with_no_adapter_folder_nothing_is_listed(tmp_path: Path) -> None:
    assert listed(tmp_path / "screen", []) == ()
    out = io.StringIO()
    print_adapters((), out)
    assert out.getvalue() == "No adapter is kept.\n"


def test_only_the_fit_a_test_chose_has_met_or_missed_the_pass_mark(
    tmp_path: Path,
) -> None:
    home = tmp_path / "screen"
    keep(home, ADAPTER, {})
    keep(home, OTHER, {})
    tested = screen_test(JOB)
    chosen = dataclasses.replace(
        tested,
        body=dataclasses.replace(
            tested.body, adapter_sha256=ADAPTER, pass_mark_met=True
        ),
    )
    found = listed(home, [*fitted(), chosen])
    assert [(k.adapter, k.pass_mark_met) for k in found] == [
        (ADAPTER, True),
        (OTHER, None),
    ]
    # Chosen, but short of the pass mark.
    short = dataclasses.replace(
        chosen, body=dataclasses.replace(chosen.body, pass_mark_met=False)
    )
    assert listed(home, [*fitted(), short])[0].pass_mark_met is False


def test_the_newest_held_out_decision_naming_the_adapter_is_its_decision(
    tmp_path: Path,
) -> None:
    home = tmp_path / "screen"
    keep(home, ADAPTER, {})
    keep(home, OTHER, {})
    named = side(tmp_path / "named.toml", SCREEN_ON)
    off = side(tmp_path / "off.toml", SCREEN_ON.replace("true", "false"))
    rows = [
        *decided("first", named, "reject", 1),
        *decided("second", named, "keep", 2),
        # Not on the held-out set, so not the adapter's decision.
        *decided("on-dev", named, "reject", 2, split="dev"),
        # The screen off names no adapter.
        *decided("off", off, "reject", 3),
    ]
    found = listed(home, rows)
    assert [(k.adapter, k.bench_decision) for k in found] == [
        (ADAPTER, "keep"),
        (OTHER, None),
    ]


def test_a_stored_config_s_screen_is_read_from_its_settings(tmp_path: Path) -> None:
    home = tmp_path / "screen"
    keep(home, ADAPTER, {})
    record = {"settings": {"screen": {"enabled": True, "adapter_sha256": ADAPTER}}}
    stored = side(tmp_path / f"{'9' * 64}.json", json.dumps(record))
    found = listed(home, decided("stored", stored, "inconclusive"))
    assert found[0].bench_decision == "inconclusive"


def test_a_side_changed_or_gone_since_its_plan_names_no_adapter(
    tmp_path: Path,
) -> None:
    home = tmp_path / "screen"
    keep(home, ADAPTER, {})
    named = side(tmp_path / "named.toml", SCREEN_ON)
    gone = side(tmp_path / "gone.toml", SCREEN_ON)
    rows = [*decided("changed", named, "keep", 1), *decided("gone", gone, "reject", 2)]
    (tmp_path / "named.toml").write_text(SCREEN_ON + "\n# changed\n")
    (tmp_path / "gone.toml").unlink()
    assert listed(home, rows)[0].bench_decision is None


def test_the_lines_for_a_person_and_for_a_program(tmp_path: Path) -> None:
    kept = KeptAdapter(ADAPTER, BASE, JOB, None, False, True, "keep")
    out = io.StringIO()
    print_adapters((kept,), out)
    assert out.getvalue() == (
        f"{ADAPTER}  base {BASE}  job {JOB}  dataset None  fresh"
        "  pass mark met  bench keep\n"
    )
    lines = io.StringIO()
    missed = dataclasses.replace(kept, pass_mark_met=False, bench_decision=None)
    untested = dataclasses.replace(missed, pass_mark_met=None)
    print_adapters((missed, untested), lines)
    assert [line.split("  ")[5:] for line in lines.getvalue().splitlines()] == [
        ["pass mark not met", "bench none"],
        ["pass mark not tested", "bench none"],
    ]
    out = io.StringIO()
    print_adapters_json((untested,), out)
    assert json.loads(out.getvalue())["pass_mark_met"] is None
    out = io.StringIO()
    print_adapters_json((kept,), out)
    assert json.loads(out.getvalue()) == {
        "adapter": ADAPTER,
        "base": BASE,
        "job": JOB,
        "dataset": None,
        "stale": False,
        "pass_mark_met": True,
        "bench_decision": "keep",
    }


def test_the_command_lists_while_another_holds_the_lock(tmp_path: Path) -> None:
    kept = KeptAdapter(ADAPTER, BASE, JOB, None, False, False, None)
    parts, out, errors = made_up_parts(tmp_path)
    parts = dataclasses.replace(parts, read_adapters=lambda: (kept,))
    held = lock_store(parts.home)
    assert held is not None
    parser = argparse.ArgumentParser()
    add_screen_parts(parser)
    assert screen_command(parser.parse_args(["adapters", "--json"]), parts) == 0
    assert screen_command(parser.parse_args(["adapters"]), parts) == 0
    lines = out.getvalue().splitlines()
    assert json.loads(lines[0])["adapter"] == ADAPTER
    assert lines[1].startswith(f"{ADAPTER}  base {BASE}")
    assert errors.getvalue() == ""
    os.close(held)


def test_a_ledger_that_cannot_be_read_is_said(tmp_path: Path) -> None:
    unread = Failure("unavailable", "none", "The made-up ledger is not there.", "t")
    parts, out, errors = made_up_parts(tmp_path)
    parts = dataclasses.replace(parts, read_adapters=lambda: unread)
    assert screen_command(argparse.Namespace(action="adapters", json=True), parts) == 1
    assert (out.getvalue(), errors.getvalue()) == (
        "",
        "The made-up ledger is not there.\n",
    )


def test_a_decision_whose_baseline_runs_the_same_adapter_says_nothing_of_it(
    tmp_path: Path,
) -> None:
    home = tmp_path / "screen"
    keep(home, ADAPTER, {})
    screened = side(tmp_path / "candidate.toml", SCREEN_ON)
    rejected = decided("first", screened, "reject")
    # A later experiment changes something else, with the adapter on both sides.
    both = side(tmp_path / "baseline.toml", SCREEN_ON + "# A made-up change.\n")
    kept = decided("second", screened, "keep", held_out_uses=2, baseline=both)
    (found,) = listed(home, [*rejected, *kept])
    assert found.bench_decision == "reject"
