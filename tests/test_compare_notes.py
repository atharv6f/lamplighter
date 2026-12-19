"""Tests for what a comparison writes for a model in place of hand-written notes."""

import dataclasses

from lamplighter.app.compare_notes import notes_for
from lamplighter.app.model_settings import LocalServer, ModelEntry
from lamplighter.app.weights_source import WeightsSource
from lamplighter.bench import HARD
from lamplighter.ports import BakeoffRow, LedgerRow, Verdict
from tests.bakeoff_kit import LOCAL_MODEL
from tests.ledger_kit import bakeoff_candidate
from tests.link.test_model_comparisons import GB, measures

SERVER = LocalServer(
    base_url="http://127.0.0.1:9940",
    weights_sha256="t" * 64,
    server="llama.cpp made-up-1",
    server_dir="~/lamplighter-models/made-up",
    count="llama_cpp",
    call_markers=(),
    thinking_cap=None,
    weights=WeightsSource(
        repo="made-up/tried-GGUF",
        revision="a" * 40,
        files=("tried.gguf",),
        folder="~/lamplighter-models/weights/tried",
    ),
)
TRIED = ModelEntry("made-up-tried", LOCAL_MODEL, None, SERVER)
# The made-up bytes of the tried weights its server's footprint leaves out.
UNSHOWN = 7_000


def shown(
    broken: bool = True,
    model: str = "made-up-27b",
    version: str = "llama.cpp made-up-1",
) -> BakeoffRow:
    """A candidate row of llama.cpp, with both behaviour verdicts and its measures."""
    row = bakeoff_candidate(model=model)
    body = dataclasses.replace(
        row.body,
        server_version=version,
        hard=(
            Verdict("broken_call_visible", broken, "A made-up broken call."),
            Verdict("prompt_over_window_caught", True, "A made-up long prompt."),
            Verdict("pinned", True, "Made-up hashes."),
            Verdict("loopback_only", True, "Made-up listen."),
        ),
        criteria=measures(180, 400, 30_000, 20 * GB),
    )
    return dataclasses.replace(row, body=body)


def by_name(rows: list[LedgerRow]) -> dict[str, Verdict]:
    return {verdict.name: verdict for verdict in notes_for(rows, TRIED, UNSHOWN).hard}


def test_with_no_row_of_its_server_the_behaviour_is_not_passed() -> None:
    notes = notes_for([], TRIED, UNSHOWN)
    verdicts = {verdict.name: verdict for verdict in notes.hard}
    assert [verdict.name for verdict in notes.hard] == list(HARD)
    assert not verdicts["broken_call_visible"].passed
    assert not verdicts["prompt_over_window_caught"].passed
    assert "Never shown for llama.cpp made-up-1" in (
        verdicts["broken_call_visible"].evidence
    )
    assert (notes.added_bytes, notes.adapter_per_request) == (UNSHOWN, "no")
    assert "Never shown" in notes.adapter_evidence


def test_how_the_server_runs_passes_loopback_and_pinned() -> None:
    verdicts = by_name([])
    assert verdicts["loopback_only"].passed
    assert "http://127.0.0.1:9940" in verdicts["loopback_only"].evidence
    assert verdicts["pinned"].passed
    assert "t" * 64 in verdicts["pinned"].evidence


def test_the_behaviour_is_carried_from_the_latest_row_of_the_same_server() -> None:
    rows: list[LedgerRow] = [shown(broken=True), shown(broken=False)]
    verdicts = by_name(rows)
    assert not verdicts["broken_call_visible"].passed
    assert verdicts["prompt_over_window_caught"].passed
    assert verdicts["broken_call_visible"].evidence == (
        "Carried from the row of llama.cpp made-up-27b: A made-up broken call."
    )
    notes = notes_for(rows, TRIED, UNSHOWN)
    assert notes.adapter_per_request == "no"
    assert notes.adapter_evidence.startswith("Carried from the row of llama.cpp")


def test_the_added_bytes_are_the_models_own_and_never_carried() -> None:
    # The row of another model added half a GB for its own weights.
    notes = notes_for([shown()], TRIED, UNSHOWN)
    assert notes.added_bytes == UNSHOWN


def test_a_row_of_another_version_of_the_server_is_not_carried() -> None:
    verdicts = by_name([shown(version="llama.cpp made-up-2")])
    assert not verdicts["broken_call_visible"].passed
    assert not verdicts["prompt_over_window_caught"].passed


def test_a_row_whose_measures_do_not_read_carries_its_verdicts_alone() -> None:
    row = shown()
    unread = dataclasses.replace(row, body=dataclasses.replace(row.body, criteria={}))
    notes = notes_for([unread], TRIED, UNSHOWN)
    assert {v.name: v.passed for v in notes.hard}["broken_call_visible"]
    assert (notes.added_bytes, notes.adapter_per_request) == (UNSHOWN, "no")


def test_the_weights_source_is_the_entrys_repository_and_revision() -> None:
    notes = notes_for([], TRIED, UNSHOWN)
    assert notes.weights_source == (
        f"https://huggingface.co/made-up/tried-GGUF at {'a' * 40}"
    )
    assert notes.quant == ""
    bare = dataclasses.replace(TRIED, local=dataclasses.replace(SERVER, weights=None))
    assert notes_for([], bare, UNSHOWN).weights_source == "Not named in the settings."
