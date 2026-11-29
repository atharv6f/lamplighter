"""The chat and the service end a run whose config a revert took out of use."""

import asyncio
from pathlib import Path

from lamplighter.adapters import FileRolloutLedger
from lamplighter.adapters.in_memory import InMemoryBlobStore, InMemoryRolloutLedger
from lamplighter.app.chat import run_spec
from lamplighter.app.main import rollout_ledger
from lamplighter.app.service import run_service
from lamplighter.core.harness_texts import CONFIG_REVERTED_NOTICE
from lamplighter.ports import RolloutLedger
from tests.rollout_kit import FIRST, override, reverted
from tests.service_kit import ended, sent_starting, served, stop_politely, until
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


def test_the_service_ends_a_run_on_a_config_taken_out_of_use(short_tmp: Path) -> None:
    made = served(short_tmp)
    ledger = made.parts.rollout
    assert isinstance(ledger, InMemoryRolloutLedger)
    stub = StubTools(WaitingClock())
    tooling = tooling_for(made.config, stub)(InMemoryBlobStore(10))
    spec = run_spec(made.config, tooling, made.parts.code_revision, private=False)

    async def scene() -> int:
        await take_out_of_use(ledger, spec.portable_config_id)
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        made.api.message("Hello.")
        notice = CONFIG_REVERTED_NOTICE[:40]
        await until(lambda: bool(sent_starting(made.api, notice)), "end the run")
        stop_politely()
        return await ended(running)

    assert asyncio.run(scene()) == 0
    assert made.model.requests == []
