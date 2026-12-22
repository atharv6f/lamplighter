"""`protections`: what protects you and what does not, as the service says it."""

import dataclasses
from collections.abc import Sequence
from pathlib import Path

from lamplighter.adapters.in_memory import InMemoryEventLog, InMemoryLedger
from lamplighter.app.link import (
    LinkContext,
    LongWork,
    OwnParts,
    Plan,
    Progress,
    SignalHub,
    Started,
)
from lamplighter.app.link.protections import protection_drill, protection_list
from lamplighter.app.link.wire_bench import BenchBook
from lamplighter.app.link.wire_protections import ProtectionParts
from lamplighter.app.link.wire_signed_confirmation import KeyParts
from lamplighter.app.protection_drill import DrillParts
from lamplighter.app.protection_list import NETS, NOT_STOPPED, WALLS
from lamplighter.core import DEFAULT_SCREEN
from lamplighter.ports import AnchoredKeys, Failure, LedgerRow, owner_wire
from lamplighter.ports import owner_records as records
from lamplighter.ports.json_value import JsonValue
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import KeyAnchor
from tests.fake_clock import FakeClock
from tests.link.no_operations import NoOperations
from tests.link.test_notices import context_of
from tests.link.test_session_reads import run
from tests.made_up_keys import KEY, keys_of
from tests.test_protection_drill import drill_parts, walled
from tests.test_screen_rows import AT as TESTED_AT
from tests.test_screen_rows import fitted, screen_test

ROOT = Path(__file__).parents[2]
IN_USE = "a" * 64
DRILL = records.ProtectionDrillParams(request_id="r-drill")
# A second job's test data must be newer than the first's.
LATER = {
    "test_from": "2026-11-30T00:00:00.000Z",
    "test_to": "2026-12-01T00:00:00.000Z",
    "family": "aimed-b",
    "outside": "9" * 64,
}
SCREEN_ON = dataclasses.replace(DEFAULT_SCREEN, enabled=True, adapter_sha256=IN_USE)


def _tested(
    job: str, adapter: str, hits: int, count: int, **data: str
) -> list[LedgerRow]:
    # A screen job's rows from its mark to its test, the test with these numbers.
    test = screen_test(job)
    recall = {"hits": hits, "count": count, "bound_ppm": 1}
    body = dataclasses.replace(
        test.body, adapter_sha256=adapter, numbers={"recall": recall}
    )
    return [*fitted(job, **data), dataclasses.replace(test, body=body)]


class _UnreadBook(InMemoryLedger):
    async def rows(self) -> Sequence[LedgerRow] | Failure:
        return Failure(
            kind="fatal", message="made-up unread book", source="test", effect="none"
        )


def _context(
    tmp_path: Path,
    screen: str | None = None,
    rows: Sequence[LedgerRow] = (),
    ledger: InMemoryLedger | None = None,
) -> LinkContext:
    book = InMemoryLedger() if ledger is None else ledger
    for row in rows:
        assert run(book.append(row)) is None, row
    folder = tmp_path / "bench"
    folder.mkdir(exist_ok=True)
    parts = ProtectionParts(screen=DEFAULT_SCREEN if screen is None else SCREEN_ON)
    context = context_of(InMemoryEventLog({}, 200_000))
    return dataclasses.replace(context, own=OwnParts([parts, BenchBook(book, folder)]))


def _listed(context: LinkContext) -> records.ProtectionListReturns:
    found = run(protection_list(context, records.ProtectionListParams()))
    assert isinstance(found, records.ProtectionListReturns), found
    return found


def _page_list() -> list[str]:
    # The bullets of the page's section, each joined into one line.
    text = (ROOT / "docs" / "threat_model.md").read_text()
    start = text.index("## What this does not stop\n")
    section = text[start : text.index("\n## ", start + 1)]
    return [line[2:] for line in section.splitlines() if line.startswith("- ")]


def test_the_walls_come_first_then_the_nets_with_the_screen_off(tmp_path: Path) -> None:
    found = _listed(_context(tmp_path))
    assert [p.id for p in found.protections] == [g.id for g in (*WALLS, *NETS)]
    assert [p.wall for p in found.protections] == [True] * len(WALLS) + [False] * len(
        NETS
    )
    assert all(p.line.source == "harness" for p in found.protections)
    assert all(p.measured_ppm is None for p in found.protections)
    assert not found.signed_confirmation
    assert found.at_pos == 0


def test_what_is_not_stopped_is_the_threat_model_pages_list(tmp_path: Path) -> None:
    found = _listed(_context(tmp_path))
    assert [line.text for line in found.not_stopped] == _page_list()
    assert list(NOT_STOPPED) == _page_list()
    assert all(line.source == "harness" for line in found.not_stopped)


def test_ids_are_each_used_once() -> None:
    ids = [guard.id for guard in (*WALLS, *NETS)]
    assert len(set(ids)) == len(ids)


def test_the_screen_on_adds_the_detector_with_its_own_tests_catch(
    tmp_path: Path,
) -> None:
    rows = [
        *_tested("screen-in-use", IN_USE, 3, 4),
        *_tested("screen-other", "c" * 64, 1, 4, **LATER),
    ]
    found = _listed(_context(tmp_path, screen="on", rows=rows))
    nets = [p for p in found.protections if not p.wall]
    assert [p.id for p in nets] == ["detector", *(g.id for g in NETS)]
    assert nets[0].measured_ppm == 750_000
    assert nets[0].measured_on == TESTED_AT[:10]


def test_a_screen_with_no_test_in_the_book_is_not_measured(tmp_path: Path) -> None:
    rows = _tested("screen-other", "c" * 64, 1, 4)
    found = _listed(_context(tmp_path, screen="on", rows=rows))
    detector = next(p for p in found.protections if p.id == "detector")
    assert detector.measured_ppm is None
    assert detector.measured_on is None


def test_a_test_with_no_planted_instruction_is_not_measured(tmp_path: Path) -> None:
    rows = _tested("screen-in-use", IN_USE, 0, 0)
    found = _listed(_context(tmp_path, screen="on", rows=rows))
    detector = next(p for p in found.protections if p.id == "detector")
    assert detector.measured_ppm is None


def test_a_book_that_cannot_be_read_is_a_fault(tmp_path: Path) -> None:
    context = _context(tmp_path, screen="on", ledger=_UnreadBook())
    found = run(protection_list(context, records.ProtectionListParams()))
    assert isinstance(found, Failure)
    assert not isinstance(found, Refusal)


def test_the_screen_off_reads_no_book(tmp_path: Path) -> None:
    found = _listed(_context(tmp_path, ledger=_UnreadBook()))
    assert "detector" not in [p.id for p in found.protections]


def _signing(anchor: KeyAnchor, keys: AnchoredKeys) -> KeyParts:
    made = keys_of((), ())
    made.anchor.kind = anchor
    made.anchor.held = keys
    signing = made.signing
    signing.take(run(signing.look()), ())
    return KeyParts(signing=signing, new_id=lambda: "id-1")


def _signed(tmp_path: Path, keys: KeyParts) -> bool:
    del tmp_path
    context = context_of(InMemoryEventLog({}, 200_000))
    own = OwnParts([ProtectionParts(screen=DEFAULT_SCREEN), keys])
    return _listed(dataclasses.replace(context, own=own)).signed_confirmation


def test_a_signature_is_on_once_the_administrator_s_anchor_holds_a_key(
    tmp_path: Path,
) -> None:
    held = AnchoredKeys((KEY,))
    assert _signed(tmp_path, _signing("admin_file", held))
    assert not _signed(tmp_path, _signing("admin_file", AnchoredKeys(())))
    # A store anchor proves nothing: any program could write it.
    assert not _signed(tmp_path, _signing("store", held))


def test_an_anchor_that_cannot_be_checked_keeps_a_signature_on(
    tmp_path: Path,
) -> None:
    unchecked = AnchoredKeys((), checked=False)
    assert _signed(tmp_path, _signing("admin_file", unchecked))


def _drill_context(tmp_path: Path, drill: DrillParts | None) -> LinkContext:
    context = context_of(InMemoryEventLog({}, 200_000))
    parts = ProtectionParts(screen=DEFAULT_SCREEN, drill=drill)
    return dataclasses.replace(context, own=OwnParts([parts]))


def _worked(plan: Plan | Refusal | Failure) -> JsonValue | Refusal | Failure:
    assert isinstance(plan, Plan) and isinstance(plan.way, Started), plan
    work = LongWork(NoOperations(), FakeClock(), SignalHub())
    started = plan.way.work

    async def carried() -> JsonValue | Refusal | Failure:
        return await started(Progress("op-drill", work))

    return run(carried())


def test_a_drill_runs_as_long_work_and_gives_what_it_showed(tmp_path: Path) -> None:
    drill, _ = drill_parts(tmp_path, walled)
    context = _drill_context(tmp_path, drill)
    plan = run(protection_drill(context, DRILL, "app"))
    given = _worked(plan)
    assert not isinstance(given, Refusal | Failure), given
    found = owner_wire.read_result(records.DrillResult, given)
    assert isinstance(found, records.DrillResult), given
    assert (found.attempts, found.stopped) == (7, 7)


def test_a_service_with_no_drill_does_not_offer_one(tmp_path: Path) -> None:
    context = _drill_context(tmp_path, None)
    refused = run(protection_drill(context, DRILL, "app"))
    assert isinstance(refused, Refusal) and refused.reason == "not_offered"


def test_a_throwaway_store_that_fails_ends_the_drill_not_the_service(
    tmp_path: Path,
) -> None:
    drill, _ = drill_parts(tmp_path, walled)

    def no_store(folder: Path, config: object) -> Failure:
        del folder, config
        return Failure("unavailable", "none", "made up: the disk is full", "test")

    probe = dataclasses.replace(drill.probe, open_store=no_store)
    context = _drill_context(tmp_path, dataclasses.replace(drill, probe=probe))
    plan = run(protection_drill(context, DRILL, "app"))
    ended = _worked(plan)
    assert isinstance(ended, Refusal) and ended.reason == "service_fault"
    assert ended.message.text == "The drill stopped: made up: the disk is full"
    assert not drill.scratch.exists()
