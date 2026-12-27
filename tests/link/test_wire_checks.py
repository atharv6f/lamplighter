"""The checks' parts: the folder and the book, and in the service, a try's."""

import dataclasses
from pathlib import Path
from typing import cast

from lamplighter.adapters import CountingIds
from lamplighter.adapters.in_memory import InMemoryJobLedger, InMemoryLedger
from lamplighter.app.link import OwnParts
from lamplighter.app.link.bench_book import BenchBook
from lamplighter.app.link.checks_parts import CheckRunning, ChecksParts, CheckTrying
from lamplighter.app.link.own_parts import wired
from lamplighter.app.link.wire_checks import wire_check_trying, wire_checks
from lamplighter.app.link.wiring import WIRES
from lamplighter.app.service import RunningService
from lamplighter.ports import Check
from tests.link.test_wire_jobs import sources_on


def _check_in(checks_dir: Path, work: str) -> Check:
    raise AssertionError(f"no check of {checks_dir} runs in {work}")


RUNNING = CheckRunning(_check_in, Path("/made-up/scratch"))


def test_the_reader_reads_checks_from_the_store_s_folder_and_tries_none(
    tmp_path: Path,
) -> None:
    book = BenchBook(InMemoryLedger())
    sources = dataclasses.replace(
        sources_on(tmp_path, InMemoryJobLedger(), None), built=OwnParts((book, RUNNING))
    )
    # The wires `main` runs, but only these: the others need stores these
    # made-up sources leave unopened.
    assert set((wire_checks, wire_check_trying)) <= set(WIRES)
    own = wired((wire_checks, wire_check_trying), sources)
    assert own.get(ChecksParts) == ChecksParts(tmp_path / "checks", book.ledger)
    assert own.find(CheckTrying) is None


def test_with_no_book_or_no_check_built_there_are_no_parts(tmp_path: Path) -> None:
    sources = sources_on(tmp_path, InMemoryJobLedger(), None)
    assert wire_checks(sources) is None
    ids = CountingIds("made-up")
    service = cast(
        RunningService,
        type("Service", (), {"parts": type("Parts", (), {"ids": ids})}),
    )
    assert wire_check_trying(dataclasses.replace(sources, service=service)) is None


def test_the_service_gives_a_try_its_check_ids_code_and_lanes(tmp_path: Path) -> None:
    ids = CountingIds("made-up")

    def workers() -> None:
        return None

    service = cast(
        RunningService,
        type(
            "Service",
            (),
            {
                "parts": type("Parts", (), {"ids": ids}),
                "workers": staticmethod(workers),
            },
        ),
    )
    sources = dataclasses.replace(
        sources_on(tmp_path, InMemoryJobLedger(), service), built=OwnParts((RUNNING,))
    )
    trying = wire_check_trying(sources)
    assert trying is not None
    assert (trying.running, trying.ids, trying.code_revision) == (
        RUNNING,
        ids,
        "made-up",
    )
    assert trying.lanes() is None
