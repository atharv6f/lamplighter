"""A chat ends a run whose config a revert took out of use."""

import asyncio
from pathlib import Path

from lamplighter.adapters import FileRolloutLedger
from lamplighter.adapters.in_memory import InMemoryBlobStore
from lamplighter.app.chat import run_spec
from lamplighter.app.main import rollout_ledger
from lamplighter.core.harness_texts import CONFIG_REVERTED_NOTICE
from lamplighter.ports import RolloutLedger
from tests.rollout_kit import FIRST, override, reverted
from tests.stub_tools import StubTools
from tests.terminal_kit import typed
from tests.test_chat_command import REVISION, chat_with, config_in
from tests.tooling_kit import tooling_for
from tests.waiting_clock import WaitingClock


async def take_out_of_use(ledger: RolloutLedger, config: str) -> None:
    """Make `config` active over another, then revert it away."""
    for row in (
        override(FIRST, None),
        override(config, FIRST),
        reverted(FIRST, config),
    ):
        assert await ledger.append(row) is None


def test_a_chat_ends_a_run_on_a_config_taken_out_of_use(tmp_path: Path) -> None:
    config = config_in(tmp_path)
    tooling = tooling_for(config, StubTools(WaitingClock()))(InMemoryBlobStore(10))
    portable = run_spec(config, tooling, REVISION, private=False).portable_config_id
    ledger = rollout_ledger(config.store.dir)
    assert isinstance(ledger, FileRolloutLedger)
    asyncio.run(take_out_of_use(ledger, portable))
    code, screen, _ = chat_with(tmp_path, typed(b"Hello.\n"), config=config)
    assert code == 0
    assert CONFIG_REVERTED_NOTICE in screen
    assert "Answer 1." not in screen
