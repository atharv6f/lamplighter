"""The audit report: the rate of wrong labels, its interval, and the weeks shown."""

import asyncio
import io
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from lamplighter.adapters import FileLedger
from lamplighter.adapters.in_memory import InMemoryLedger
from lamplighter.app.audit import AuditParts, audit_report
from lamplighter.app.main import main
from lamplighter.core import audit_lines, iso_week
from lamplighter.ports import Failure, LedgerRow
from tests.fake_clock import FakeClock
from tests.ledger_kit import audited, planted

# A Wednesday in ISO week 48 of 2026.
TODAY = date(2026, 11, 25)


@pytest.mark.parametrize(
    ("day", "week"),
    [
        (date(2026, 11, 23), "2026-W48"),
        (date(2026, 11, 29), "2026-W48"),
        (date(2026, 11, 30), "2026-W49"),
        # ISO weeks cross the year: these days are in the next year's week 1
        # or the last year's week 53.
        (date(2025, 12, 29), "2026-W01"),
        (date(2027, 1, 3), "2026-W53"),
    ],
)
def test_a_day_is_in_its_iso_week(day: date, week: str) -> None:
    assert iso_week(day) == week


def test_with_no_labels_each_line_says_so() -> None:
    assert audit_lines([], TODAY) == [
        "All weeks: no labels yet",
        "Week 2026-W45: no labels yet",
        "Week 2026-W46: no labels yet",
        "Week 2026-W47: no labels yet",
        "Week 2026-W48: no labels yet",
    ]


def test_the_rate_is_shown_for_all_weeks_each_check_and_each_of_the_last_four() -> None:
    labels = [
        audited("run-1", "2026-W48", "wrong"),
        audited("run-2", "2026-W48"),
        audited("run-3", "2026-W46", "wrong", check_id="claims"),
        audited("run-4", "2026-W46"),
        # Older than the last 4 weeks: in all weeks and its check, in no week line.
        audited("run-5", "2026-W40"),
    ]
    assert audit_lines(labels, TODAY) == [
        "All weeks: 2 wrong of 5: 40.0%, Wilson 95% 11.8% to 76.9%",
        "Check claims: 1 wrong of 1: 100.0%, Wilson 95% 20.7% to 100.0%",
        "Check made-up-check: 1 wrong of 4: 25.0%, Wilson 95% 4.6% to 69.9%",
        "Week 2026-W45: no labels yet",
        "Week 2026-W46: 1 wrong of 2: 50.0%, Wilson 95% 9.5% to 90.5%",
        "Week 2026-W47: no labels yet",
        "Week 2026-W48: 1 wrong of 2: 50.0%, Wilson 95% 9.5% to 90.5%",
    ]


@pytest.mark.parametrize(
    ("today", "weeks"),
    [
        # A Sunday and the Monday after it: the last day of a week and the first.
        (date(2026, 11, 29), ["2026-W45", "2026-W46", "2026-W47", "2026-W48"]),
        (date(2026, 11, 30), ["2026-W46", "2026-W47", "2026-W48", "2026-W49"]),
        # Across the end of 2026, which has a week 53.
        (date(2027, 1, 4), ["2026-W51", "2026-W52", "2026-W53", "2027-W01"]),
    ],
)
def test_the_weeks_shown_are_this_one_and_the_3_before(
    today: date, weeks: list[str]
) -> None:
    shown = [line.split(":")[0] for line in audit_lines([], today)[1:]]
    assert shown == [f"Week {week}" for week in weeks]


def test_no_wrong_label_is_a_rate_of_nothing_with_its_interval_above_it() -> None:
    labels = [audited(f"run-{n}") for n in range(10)]
    assert audit_lines(labels, TODAY)[0] == (
        "All weeks: 0 wrong of 10: 0.0%, Wilson 95% 0.0% to 27.8%"
    )


def _report(rows: list[LedgerRow]) -> tuple[int, str, str]:
    book = InMemoryLedger()
    for row in rows:
        assert asyncio.run(book.append(row)) is None
    out, errors = io.StringIO(), io.StringIO()
    clock = FakeClock()
    clock.wall = datetime(2026, 11, 25, 9, tzinfo=UTC)
    code = asyncio.run(audit_report(AuditParts(book, clock, out, errors)))
    return code, out.getvalue(), errors.getvalue()


def test_the_report_reads_only_the_labels_of_the_ledger() -> None:
    code, out, _ = _report([planted(), audited("run-1", answer="wrong")])
    assert code == 0
    assert out.splitlines()[:2] == [
        "All weeks: 1 wrong of 1: 100.0%, Wilson 95% 20.7% to 100.0%",
        "Check made-up-check: 1 wrong of 1: 100.0%, Wilson 95% 20.7% to 100.0%",
    ]
    assert out.splitlines()[-1].startswith("Week 2026-W48: 1 wrong of 1")


class _Unreadable(InMemoryLedger):
    async def rows(self) -> Failure:  # type: ignore[override]
        return Failure(
            kind="unavailable",
            effect="none",
            message="The made-up ledger could not be read.",
            source="test",
        )


def test_a_ledger_that_cannot_be_read_is_said_and_nothing_is_reported() -> None:
    out, errors = io.StringIO(), io.StringIO()
    parts = AuditParts(_Unreadable(), FakeClock(), out, errors)
    assert asyncio.run(audit_report(parts)) == 1
    assert errors.getvalue() == "The made-up ledger could not be read.\n"
    assert out.getvalue() == ""


def test_the_command_reads_the_bench_s_ledger_without_a_settings_file(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    bench = tmp_path / "lamplighter-bench"
    bench.mkdir()
    label = audited(answer="wrong")
    assert asyncio.run(FileLedger(bench / "ledger.jsonl").append(label)) is None
    missing = tmp_path / "missing.toml"
    assert main(["--config", str(missing), "audit", "report"]) == 0
    out, errors = capsys.readouterr()
    assert out.splitlines()[0] == (
        "All weeks: 1 wrong of 1: 100.0%, Wilson 95% 20.7% to 100.0%"
    )
    assert len(out.splitlines()) == 6
    assert errors == ""
