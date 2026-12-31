"""The run record's parts, as a process wires them."""

from pathlib import Path

from lamplighter.adapters.in_memory import InMemoryJobLedger
from lamplighter.app.link.wire_run_record import wire_run_record
from tests.link.test_wire_jobs import sources_on


def test_only_a_provider_that_never_gives_thinking_itself_is_said_to_sum_it_up(
    tmp_path: Path,
) -> None:
    sources = sources_on(tmp_path, InMemoryJobLedger(), None)
    summarized_by = wire_run_record(sources).summarized_by
    # A model on this Mac, and one behind OpenRouter, may give all of it.
    assert summarized_by == {"anthropic", "openai", "chatgpt", "google"}
    sources.stores.connection.close()
