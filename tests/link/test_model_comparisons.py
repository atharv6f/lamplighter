"""The comparisons of models, read from the bench's book."""

import asyncio
import dataclasses
from collections.abc import Sequence
from pathlib import Path

from lamplighter.adapters.in_memory import InMemoryLedger
from lamplighter.app.link import OwnParts
from lamplighter.app.link.model_comparisons import model_compared
from lamplighter.app.link.wire_bench import BenchBook
from lamplighter.bench import (
    CandidateMeasures,
    FirstToken,
    PeakMemory,
    Speeds,
    UsableReplies,
)
from lamplighter.ports import (
    ExperimentLedger,
    Failure,
    JsonObject,
    LedgerRow,
    Verdict,
    to_plain,
)
from lamplighter.ports.owner_records import (
    ComparisonRow,
    ModelComparedParams,
    ModelComparedReturns,
)
from tests.ledger_kit import bakeoff_candidate, bakeoff_comparison, bakeoff_rule
from tests.link.version_kit import version_link

GB = 1_000_000_000
HARD = ("broken_call_visible", "prompt_over_window_caught", "loopback_only", "pinned")


def measures(
    usable: int, first_ms: int, speed_milli: int, footprint: int
) -> JsonObject:
    plain = to_plain(
        CandidateMeasures(
            usable_replies=UsableReplies(
                usable=usable,
                total=200,
                each=("usable",) * usable + ("unparsed",) * (200 - usable),
                calls=10,
                good_calls=10,
            ),
            first_token_ms=FirstToken(median_ms=first_ms, each_ms=(first_ms,)),
            tokens_per_second=Speeds(
                prompt_8k_milli=900_000,
                generation_8k_milli=speed_milli + 5_000,
                prompt_32k_milli=700_000,
                generation_32k_milli=speed_milli,
                server_timings={},
            ),
            peak_memory=PeakMemory(
                footprint_bytes=footprint,
                added_bytes=GB // 2,
                pressure_level=1,
                reads=300,
                longest_gap_ms=1_000,
            ),
            adapter_per_request="no",
            adapter_evidence="Made up.",
            forced_schema=Verdict("forced_schema", True, "Made up."),
        )
    )
    assert isinstance(plain, dict)
    return plain


def measured(model: str, criteria: JsonObject, passed: int = 4) -> LedgerRow:
    row = bakeoff_candidate(model=model)
    hard = tuple(
        Verdict(name, place < passed, "Made up.") for place, name in enumerate(HARD)
    )
    body = dataclasses.replace(row.body, criteria=criteria, hard=hard)
    return dataclasses.replace(row, body=body)


def at(row: LedgerRow, when: str) -> LedgerRow:
    return dataclasses.replace(row, at=when)


def book_of(rows: Sequence[LedgerRow]) -> InMemoryLedger:
    book = InMemoryLedger()
    for row in rows:
        refused = asyncio.run(book.append(row))
        assert refused is None, refused
    return book


def compared(
    tmp_path: Path, ledger: ExperimentLedger, folder: Path | None = None
) -> ModelComparedReturns | Failure:
    link = version_link(tmp_path)
    bench = BenchBook(ledger, tmp_path if folder is None else folder)
    link.context = dataclasses.replace(link.context, own=OwnParts([bench]))
    return asyncio.run(model_compared(link.context, ModelComparedParams()))


IN_USE = measures(usable=190, first_ms=1_200, speed_milli=44_000, footprint=30 * GB)
TRIED = measures(usable=196, first_ms=900, speed_milli=52_000, footprint=20 * GB)


def test_each_comparison_gives_both_models_figures_newest_first(tmp_path: Path) -> None:
    rows = [
        bakeoff_rule(),
        measured("made-up-27b", IN_USE),
        measured("made-up-tried", TRIED, passed=3),
        at(bakeoff_comparison(verdict="better"), "2026-11-28T15:00:00.000000Z"),
        measured("made-up-small", TRIED),
        at(
            bakeoff_comparison("made-up-small", verdict="no_clear_difference"),
            "2026-11-28T16:00:00.000000Z",
        ),
    ]
    got = compared(tmp_path, book_of(rows))
    assert isinstance(got, ModelComparedReturns), got
    newest, first = got.comparisons
    assert (newest.model, newest.verdict) == ("made-up-small", "no_clear_difference")
    assert newest.ran_at == "2026-11-28T16:00:00.000000Z"
    assert (first.model, first.against, first.verdict) == (
        "made-up-tried",
        "made-up-27b",
        "better",
    )
    assert first.ran_at == "2026-11-28T15:00:00.000000Z"
    assert (first.requirements_met, first.requirements) == (3, 4)
    assert first.rows == (
        ComparisonRow(
            measure="usable_replies", tried=98.0, in_use=95.0, unit="percent"
        ),
        ComparisonRow(
            measure="first_word_seconds", tried=0.9, in_use=1.2, unit="seconds"
        ),
        ComparisonRow(
            measure="tokens_per_second",
            tried=52.0,
            in_use=44.0,
            unit="tokens_per_second",
        ),
        ComparisonRow(
            measure="peak_memory_bytes",
            tried=20.5 * GB,
            in_use=30.5 * GB,
            unit="bytes",
        ),
    )


def test_a_comparison_reads_the_latest_rows_written_before_it(tmp_path: Path) -> None:
    again = measures(usable=180, first_ms=1_000, speed_milli=40_000, footprint=GB)
    later = measures(usable=10, first_ms=9_000, speed_milli=1_000, footprint=GB)
    rows = [
        bakeoff_rule(),
        measured("made-up-27b", IN_USE),
        measured("made-up-tried", TRIED),
        measured("made-up-tried", again),
        bakeoff_comparison(),
        measured("made-up-tried", later),
    ]
    got = compared(tmp_path, book_of(rows))
    assert isinstance(got, ModelComparedReturns), got
    (only,) = got.comparisons
    assert only.rows[0].tried == 90.0


def test_measures_that_do_not_read_show_no_figures(tmp_path: Path) -> None:
    rows = [
        bakeoff_rule(),
        measured("made-up-27b", IN_USE),
        measured("made-up-tried", {"usable_replies": "made up"}),
        bakeoff_comparison(verdict="worse"),
    ]
    got = compared(tmp_path, book_of(rows))
    assert isinstance(got, ModelComparedReturns), got
    (only,) = got.comparisons
    assert [row.tried for row in only.rows] == [None] * 4
    assert only.rows[0].in_use == 95.0


def test_with_no_bench_folder_there_is_no_comparison(tmp_path: Path) -> None:
    class Unread(InMemoryLedger):
        async def rows(self) -> Sequence[LedgerRow] | Failure:
            raise AssertionError("a book that is not there was read")

    got = compared(tmp_path, Unread(), folder=tmp_path / "not-made")
    assert isinstance(got, ModelComparedReturns), got
    assert got.comparisons == ()


def test_a_book_that_cannot_be_read_is_given_back(tmp_path: Path) -> None:
    failure = Failure("unavailable", "none", "Made-up unreadable line.", "ledger")

    class Broken(InMemoryLedger):
        async def rows(self) -> Sequence[LedgerRow] | Failure:
            return failure

    assert compared(tmp_path, Broken()) == failure


def test_rows_of_other_stages_are_not_comparisons(tmp_path: Path) -> None:
    rows = [bakeoff_rule(), measured("made-up-27b", IN_USE)]
    got = compared(tmp_path, book_of(rows))
    assert isinstance(got, ModelComparedReturns), got
    assert got.comparisons == ()
