"""The audit's parts: the book `app/main.py` opened, and in the service, a label's."""

import dataclasses
from pathlib import Path
from typing import cast

from lamplighter.adapters import CountingIds
from lamplighter.adapters.in_memory import (
    InMemoryEffectLedger,
    InMemoryJobLedger,
    InMemoryLedger,
)
from lamplighter.app.link import OwnParts
from lamplighter.app.link.audit_parts import AuditParts, LabelGiving
from lamplighter.app.link.bench_book import BenchBook
from lamplighter.app.link.own_parts import wired
from lamplighter.app.link.wire_audit import wire_audit, wire_label_giving
from lamplighter.app.link.wiring import WIRES
from lamplighter.app.service import RunningService
from tests.fake_clock import FakeClock
from tests.link.test_wire_jobs import sources_on


def test_the_reader_reads_labels_from_the_book_and_gives_none() -> None:
    book = BenchBook(InMemoryLedger())
    folder = Path("/made-up/store")
    sources = dataclasses.replace(
        sources_on(folder, InMemoryJobLedger(), None), built=OwnParts((book,))
    )
    # The wires `main` runs, but only these: the others need stores these
    # made-up sources leave unopened.
    assert set((wire_audit, wire_label_giving)) <= set(WIRES)
    own = wired((wire_audit, wire_label_giving), sources)
    parts = own.get(AuditParts)
    assert (parts.ledger, parts.log, parts.store_dir) == (
        book.ledger,
        sources.stores.log,
        folder,
    )
    assert own.find(LabelGiving) is None


def test_with_no_book_opened_the_audit_has_no_parts() -> None:
    sources = sources_on(Path("/made-up/store"), InMemoryJobLedger(), None)
    assert wire_audit(sources) is None


def test_the_service_gives_a_label_its_changes_ids_and_code() -> None:
    effects = InMemoryEffectLedger(FakeClock(), 200_000)
    ids = CountingIds("made-up")
    stores = type("Stores", (), {"ledger": effects})
    service = cast(
        RunningService,
        type(
            "Service",
            (),
            {
                "opened": type("Opened", (), {"stores": stores}),
                "parts": type("Parts", (), {"ids": ids}),
            },
        ),
    )
    sources = sources_on(Path("/made-up/store"), InMemoryJobLedger(), service)
    giving = wire_label_giving(sources)
    assert giving == LabelGiving(effects, ids, "made-up")
