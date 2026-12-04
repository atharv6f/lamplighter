"""The screen's forget: an adapter goes only when nothing that may run needs it."""

import argparse
import asyncio
import dataclasses
import io
import json
import os
from pathlib import Path

import pytest

from lamplighter.adapters.in_memory import (
    InMemoryConfigStore,
    InMemoryLedger,
    InMemoryRolloutLedger,
)
from lamplighter.app.config_record import refused_config
from lamplighter.app.screen_commands import BUSY, screen_command
from lamplighter.app.screen_forget import ForgetParts, forget_adapter
from lamplighter.app.screen_sweep import SweptStore, sweep_datasets
from lamplighter.app.single_instance import lock_store
from lamplighter.ports import Failure, LedgerRow, RolloutRow, ScreenFitRow
from tests.config_kit import made_up_record
from tests.rollout_kit import candidate, gate_passed, override, whole_rollout
from tests.settings_text import GOOD
from tests.test_screen_commands import made_up_parts
from tests.test_screen_rows import JOB, fitted, screen_test
from tests.test_screen_settings import ON

# The adapter the made-up `[screen]` names.
NAMED = "2" * 64


class Forgetting:
    """A kept adapter, a rollout of made-up configs, and the bench's ledger."""

    def __init__(self, tmp_path: Path) -> None:
        self.tmp_path = tmp_path
        self.home = tmp_path / "screen"
        self.folder = self.home / "adapters" / NAMED
        (self.folder / "adapter").mkdir(parents=True)
        manifest = {"base": "1" * 64, "dataset": "3" * 64, "job": "screen-made-up"}
        (self.folder / "manifest.json").write_text(json.dumps(manifest))
        self.rollout = InMemoryRolloutLedger()
        self.configs = InMemoryConfigStore(refused_config)
        self.ledger = InMemoryLedger()
        self.out = io.StringIO()
        # Two configs that name the adapter, and two that do not.
        self.screened = self.stored("screened", GOOD + ON)
        self.also_screened = self.stored(
            "also", GOOD.replace("max_steps = ", "max_steps = 9 #") + ON
        )
        self.plain = self.stored("plain", GOOD)
        self.other_plain = self.stored(
            "other", GOOD.replace("max_steps = ", "max_steps = 8 #")
        )

    def stored(self, name: str, text: str) -> str:
        put = asyncio.run(self.configs.put(made_up_record(self.tmp_path / name, text)))
        assert isinstance(put, str)
        return put

    def with_rows(self, rows: list[RolloutRow]) -> None:
        for row in rows:
            assert asyncio.run(self.rollout.append(row)) is None

    def with_bench(self, rows: list[LedgerRow]) -> None:
        for row in rows:
            assert asyncio.run(self.ledger.append(row)) is None

    def parts(self) -> ForgetParts:
        return ForgetParts(self.home, self.rollout, self.configs, self.ledger, self.out)

    def forget(self, adapter: str = NAMED) -> Failure | None:
        return asyncio.run(forget_adapter(adapter, self.parts()))

    def refused(self) -> str:
        found = self.forget()
        assert isinstance(found, Failure)
        assert self.folder.is_dir()
        return found.message


@pytest.fixture
def forgetting(tmp_path: Path) -> Forgetting:
    return Forgetting(tmp_path)


def test_an_adapter_nothing_needs_is_removed_whole(forgetting: Forgetting) -> None:
    forgetting.with_rows([override(forgetting.plain, None)])
    assert forgetting.forget() is None
    assert list((forgetting.home / "adapters").iterdir()) == []
    assert forgetting.out.getvalue() == ""


def test_an_adapter_the_active_config_names_is_kept(forgetting: Forgetting) -> None:
    forgetting.with_rows([override(forgetting.screened, None)])
    assert forgetting.refused() == (
        f"The adapter {NAMED} is named by the active config, {forgetting.screened}."
    )


def test_an_adapter_the_candidate_in_rollout_names_is_kept(
    forgetting: Forgetting,
) -> None:
    plain, screened = forgetting.plain, forgetting.screened
    forgetting.with_rows(
        [
            override(plain, None),
            candidate(screened, plain),
            gate_passed(screened, plain),
        ]
    )
    assert forgetting.refused() == (
        f"The adapter {NAMED} is named by the candidate, {screened}."
    )


def test_an_adapter_a_candidate_not_yet_gated_names_is_kept(
    forgetting: Forgetting,
) -> None:
    plain, screened = forgetting.plain, forgetting.screened
    forgetting.with_rows([override(plain, None), candidate(screened, plain)])
    assert forgetting.refused() == (
        f"The adapter {NAMED} is named by a candidate not out of use, {screened}."
    )


def test_an_adapter_the_config_a_revert_makes_active_names_is_kept(
    forgetting: Forgetting,
) -> None:
    screened, plain = forgetting.screened, forgetting.plain
    forgetting.with_rows(whole_rollout(plain, screened))
    assert forgetting.refused() == (
        f"The adapter {NAMED} is named by the config a revert makes active, {screened}."
    )


def test_an_older_config_that_names_it_is_said_and_the_adapter_goes(
    forgetting: Forgetting,
) -> None:
    screened, plain, other = (
        forgetting.screened,
        forgetting.plain,
        forgetting.other_plain,
    )
    forgetting.with_rows(
        [*whole_rollout(plain, screened), *whole_rollout(other, plain)[1:]]
    )
    assert forgetting.forget() is None
    assert not forgetting.folder.exists()
    assert forgetting.out.getvalue() == (
        f"The config {screened} names this adapter, so a revert to it would run"
        " unscreened.\n"
    )


def test_a_promoted_config_since_replaced_is_said_and_the_adapter_goes(
    forgetting: Forgetting,
) -> None:
    plain, screened = forgetting.plain, forgetting.screened
    other, last = forgetting.other_plain, forgetting.stored("last", GOOD + "\n")
    # Each made active by the gate: each keeps its candidate row.
    forgetting.with_rows(
        [
            override(plain, None),
            *whole_rollout(screened, plain)[1:],
            *whole_rollout(other, screened)[1:],
            *whole_rollout(last, other)[1:],
        ]
    )
    assert forgetting.forget() is None
    assert not forgetting.folder.exists()
    assert forgetting.out.getvalue() == (
        f"The config {screened} names this adapter, so a revert to it would run"
        " unscreened.\n"
    )


def test_a_kill_after_the_rename_is_ended_by_the_next_sweep(
    forgetting: Forgetting,
) -> None:
    def no_store() -> SweptStore | Failure:
        raise AssertionError("with no dataset, no store is opened")

    going = forgetting.home / "adapters" / f"{NAMED}.tmp"
    forgetting.folder.rename(going)
    assert asyncio.run(sweep_datasets(no_store, forgetting.home)) is None
    assert list((forgetting.home / "adapters").iterdir()) == []


def test_a_fit_of_a_job_not_yet_tested_is_kept(forgetting: Forgetting) -> None:
    # The job's first fit gave this adapter.
    rows = fitted()
    first = next(r for r in rows if isinstance(r, ScreenFitRow))
    named = dataclasses.replace(
        first, body=dataclasses.replace(first.body, adapter_sha256=NAMED)
    )
    forgetting.with_bench([named if r is first else r for r in rows])
    assert forgetting.refused() == (
        f"The adapter {NAMED} is a fit of the job {JOB}, which has no test yet."
    )
    forgetting.with_bench([screen_test(JOB)])
    assert forgetting.forget() is None
    assert not forgetting.folder.exists()


def test_a_kill_after_the_rename_is_ended_by_the_next_forget(
    forgetting: Forgetting,
) -> None:
    going = forgetting.home / "adapters" / f"{NAMED}.tmp"
    forgetting.folder.rename(going)
    assert forgetting.forget() is None
    assert list((forgetting.home / "adapters").iterdir()) == []
    found = forgetting.forget()
    assert isinstance(found, Failure)
    assert found.message == f"No adapter {NAMED} is kept."


def test_a_name_that_is_no_hash_is_refused(forgetting: Forgetting) -> None:
    found = forgetting.forget("../" + NAMED)
    assert isinstance(found, Failure)
    assert "64 lowercase hex characters" in found.message
    assert forgetting.folder.is_dir()


def test_a_config_the_store_cannot_give_keeps_the_adapter(
    forgetting: Forgetting,
) -> None:
    forgetting.with_rows([override("4" * 64, None)])
    forgetting.refused()


def test_forget_holds_the_screen_s_lock_and_sweeps_first(
    forgetting: Forgetting,
) -> None:
    parts, _, errors = made_up_parts(forgetting.tmp_path)
    parts = dataclasses.replace(
        parts, home=forgetting.home, open_forget=forgetting.parts
    )
    words = argparse.Namespace(action="forget", adapter=NAMED)
    held = lock_store(forgetting.home)
    assert held is not None
    assert screen_command(words, parts) == 1
    assert errors.getvalue() == BUSY + "\n"
    assert forgetting.folder.is_dir()
    os.close(held)
    swept: list[bool] = []
    parts = dataclasses.replace(parts, sweep=lambda: swept.append(True))
    assert screen_command(words, parts) == 0
    assert swept == [True]
    assert not forgetting.folder.exists()
