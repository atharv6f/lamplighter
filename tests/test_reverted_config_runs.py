"""A chat ends a run whose config a revert took out of use."""

import asyncio
import threading
from pathlib import Path

from lamplighter.adapters import ScriptedReply
from lamplighter.app.config_record import config_record
from lamplighter.app.main import config_store, rollout_ledger
from lamplighter.core.harness_texts import CONFIG_REVERTED_NOTICE
from lamplighter.ports import ModelRequest, RolloutLedger, config_record_id
from tests.model_by_request import assistant_turns
from tests.rollout_kit import override, reverted
from tests.terminal_kit import typed
from tests.test_chat_command import USAGE, chat_with, config_in
from tests.test_service_caps import CURRENT_TIME
from tests.test_service_run_config import variant_of


async def take_out_of_use(ledger: RolloutLedger, config: str, other: str) -> None:
    """Make `other` active over `config`, then revert to `config` and away."""
    for row in (
        override(other, config),
        override(config, other),
        reverted(other, config),
    ):
        assert await ledger.append(row) is None


def test_a_chat_ends_a_run_on_a_config_taken_out_of_use(tmp_path: Path) -> None:
    config = config_in(tmp_path)
    own = config_record_id(config_record(config))
    ledger = rollout_ledger(config.store.dir)
    # The next run takes the config reverted to, so the store holds it.
    other = asyncio.run(
        config_store(config.store.dir).put(config_record(variant_of(config)))
    )
    assert isinstance(other, str), other
    calls: list[ModelRequest] = []

    def reverted_during_the_call(request: ModelRequest) -> ScriptedReply:
        calls.append(request)
        if assistant_turns(request) == 0:
            # The revert lands while the run's first model call is out. The
            # rows are written from a thread of their own, as by `lamplighter
            # config revert` in another process, since the chat's own loop
            # is busy with this call.
            writer = threading.Thread(
                target=lambda: asyncio.run(take_out_of_use(ledger, own, other))
            )
            writer.start()
            writer.join()
            # A tool call gives the run a next step, and that step ends it.
            return ScriptedReply((CURRENT_TIME,), "tool_calls", USAGE)
        return ScriptedReply((), "end", USAGE)

    code, screen, errors = chat_with(
        tmp_path, typed(b"Hello.\n"), choose=reverted_during_the_call, config=config
    )
    assert (code, errors) == (0, ""), screen
    assert CONFIG_REVERTED_NOTICE in screen
    assert len(calls) == 1
