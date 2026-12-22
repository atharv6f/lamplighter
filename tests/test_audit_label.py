"""`lamplighter audit`: the week's sample of runs that passed, and your labels."""

import asyncio
import fcntl
import hashlib
import io
import os
import shutil
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from lamplighter.adapters import CountingIds, FileBlobStore
from lamplighter.adapters.in_memory import InMemoryLedger
from lamplighter.app.audit_label import LabelMade, LabelParts, label_row, label_runs
from lamplighter.app.main import main
from lamplighter.core import AuditedRun, run_turn
from lamplighter.ports import (
    AuditRow,
    BlobHandle,
    Event,
    EventLog,
    Failure,
    LedgerRow,
    from_stored,
    utc_text,
)
from tests.fake_clock import FakeClock
from tests.ledger_kit import audited
from tests.loop_kit import Loop, in_memory, in_order, note_tools
from tests.model_by_request import ModelByRequest
from tests.run_history import SESSION, SPEC, inbound
from tests.test_audit_sample import PASS
from tests.test_run_rules import DONE, calls, note
from tests.test_trace_commands import saved, settings
from tests.waiting_clock import JumpingClock

QUESTION = "Note the made-up numbers."
WEEK = "2026-W48"


def ran_once(text: str = QUESTION) -> Loop:
    """Give the loop after one run that the claim check passed."""

    async def scenario() -> Loop:
        clock = JumpingClock()
        model = ModelByRequest(in_order(calls(note("c1")), DONE), clock, 0.0)
        loop = in_memory(model, clock, note_tools(clock))
        await loop.inbox.accept(inbound("n1", text))
        await run_turn(SESSION, SPEC, loop.deps)
        return loop

    return asyncio.run(scenario())


@dataclass
class Audit:
    """The parts of one audit over a loop's stores, and what it printed."""

    loop: Loop
    root: Path
    answers: list[str]
    ledger: InMemoryLedger = field(default_factory=InMemoryLedger)
    clock: FakeClock = field(default_factory=FakeClock)
    out: io.StringIO = field(default_factory=io.StringIO)
    errors: io.StringIO = field(default_factory=io.StringIO)
    log: EventLog | None = None

    @property
    def store(self) -> Path:
        return self.root / "store"

    def parts(self) -> LabelParts:
        # `ask` pops from the end, so the answers are kept last first.
        return LabelParts(
            log=self.log or self.loop.log,
            effects=self.loop.ledger,
            store_dir=self.store,
            ledger=self.ledger,
            clock=self.clock,
            ids=CountingIds("label"),
            root=self.root,
            ask=lambda: self.answers.pop() if self.answers else "",
            out=self.out,
            errors=self.errors,
        )

    def run(self) -> int:
        return asyncio.run(label_runs(self.parts()))

    def labels(self) -> list[AuditRow]:
        rows: Sequence[LedgerRow] | Failure = asyncio.run(self.ledger.rows())
        assert not isinstance(rows, Failure)
        return [row for row in rows if isinstance(row, AuditRow)]

    def run_end(self) -> Event:
        events = asyncio.run(self.loop.log.read(SESSION, 0))
        assert not isinstance(events, Failure)
        (end,) = [event for event in events if event.type == "run_end"]
        return end

    def run_id(self) -> str:
        run_id = self.run_end().run_id
        assert run_id is not None
        return run_id


def audit(tmp_path: Path, *answers: str, text: str = QUESTION) -> Audit:
    return Audit(ran_once(text), tmp_path, list(reversed(answers)))


def test_a_run_you_call_right_is_kept_with_the_text_you_were_shown(
    tmp_path: Path,
) -> None:
    made = audit(tmp_path, "r")
    assert made.run() == 0, made.errors.getvalue()
    (label,) = made.labels()
    run_id = made.run_id()
    packet = made.store / "audit" / SESSION / f"{run_id}.txt"
    shown = packet.read_bytes()
    assert label.body.week == WEEK
    assert (label.body.session_id, label.body.run_id) == (SESSION, run_id)
    assert (label.body.check_id, label.body.strength) == ("claims", "necessary_only")
    assert label.body.answer == "right"
    assert label.body.packet == f"audit/{SESSION}/{run_id}.txt"
    assert label.body.packet_hash == hashlib.sha256(shown).hexdigest()
    assert label.code_revision == "unknown"
    text = shown.decode()
    assert f"    {QUESTION}\n" in text
    assert "    All done.\n    \n    [Check: pass, claims, necessary only.]" in text
    assert "Verdict: pass, by the check claims" in text
    assert text in made.out.getvalue()
    assert made.out.getvalue().endswith(
        "Kept 1 labels. To see the rate: lamplighter audit report\n"
    )
    # The packet is in a folder that is yours alone, and no new file is left.
    assert sorted(os.listdir(packet.parent)) == [packet.name]
    assert packet.stat().st_mode & 0o777 == 0o600


def test_a_run_you_call_wrong_is_kept_as_wrong(tmp_path: Path) -> None:
    made = audit(tmp_path, "w")
    assert made.run() == 0
    assert [label.body.answer for label in made.labels()] == ["wrong"]


def test_a_skipped_run_keeps_nothing_and_is_shown_again_next_time(
    tmp_path: Path,
) -> None:
    made = audit(tmp_path, "s")
    assert made.run() == 0
    assert made.labels() == []
    assert not (made.store / "audit" / SESSION).exists()
    made.answers[:] = ["r"]
    assert made.run() == 0
    assert len(made.labels()) == 1


def test_an_answer_that_is_not_r_w_or_s_is_asked_again(tmp_path: Path) -> None:
    made = audit(tmp_path, "yes", " W \n")
    assert made.run() == 0
    assert [label.body.answer for label in made.labels()] == ["wrong"]
    assert made.out.getvalue().count("Right, wrong or skip? [r/w/s]") == 2


def test_when_your_input_ends_the_audit_stops_and_keeps_nothing(
    tmp_path: Path,
) -> None:
    made = audit(tmp_path)
    assert made.run() == 0
    assert made.labels() == []
    assert made.out.getvalue().endswith(
        "Kept 0 labels. To see the rate: lamplighter audit report\n"
    )


def test_a_labelled_run_is_never_shown_again(tmp_path: Path) -> None:
    made = audit(tmp_path, "r")
    assert made.run() == 0
    made.out = io.StringIO()
    assert made.run() == 0
    assert made.out.getvalue() == (
        "No run that passed in the last 7 days is left to label.\n"
    )
    assert len(made.labels()) == 1


def test_a_label_of_another_week_leaves_the_run_out_too(tmp_path: Path) -> None:
    made = audit(tmp_path, "r")
    label = audited(made.run_id(), session_id=SESSION, at="2026-11-18T09:00:00.000Z")
    assert label.body.week == "2026-W47"
    assert asyncio.run(made.ledger.append(label)) is None
    assert made.run() == 0
    assert "No run that passed in the last 7 days is left to label." in (
        made.out.getvalue()
    )


def test_a_run_that_ended_over_7_days_ago_is_not_shown(tmp_path: Path) -> None:
    made = audit(tmp_path, "r")
    ended = datetime.fromisoformat(made.run_end().at)
    made.clock.wall = ended + timedelta(days=7, milliseconds=1)
    assert made.run() == 0
    assert made.labels() == []
    # Exactly 7 days after is still in the window.
    made.clock.wall = ended + timedelta(days=7)
    assert made.run() == 0
    assert len(made.labels()) == 1


def test_what_a_run_said_is_shown_with_each_control_character_as_an_escape(
    tmp_path: Path,
) -> None:
    made = audit(tmp_path, "r", text="Made-up \x1b[2J words")
    assert made.run() == 0
    assert "Made-up \\x1b[2J words" in made.out.getvalue()
    assert "\x1b" not in made.out.getvalue()
    packet = made.store / made.labels()[0].body.packet
    assert "Made-up \\x1b[2J words" in packet.read_text()


class _DeletedAfter:
    """A log whose session the service deletes once the audit has read `reads` times.

    The delete commits and then removes the session's packets, as
    `store delete` does. The audit reads twice to gather the runs, and
    once more to see that the run's session is still there.
    """

    def __init__(self, log: EventLog, packets: Path, reads: int) -> None:
        self._log = log
        self._packets = packets
        self._reads = reads

    async def tail(self, after_pos: int, limit: int) -> tuple[Event, ...] | Failure:
        events = await self._log.tail(after_pos, limit)
        assert not isinstance(events, Failure)
        self._reads -= 1
        if self._reads >= 0:
            if self._reads == 0:
                shutil.rmtree(self._packets, ignore_errors=True)
            return events
        return tuple(event for event in events if event.session_id != SESSION)


def test_a_session_deleted_while_you_looked_keeps_no_label_and_no_packet(
    tmp_path: Path,
) -> None:
    made = audit(tmp_path, "r")
    made.log = _DeletedAfter(made.loop.log, made.store / "audit" / SESSION, 2)  # type: ignore[assignment]
    assert made.run() == 0
    assert made.labels() == []
    assert not (made.store / "audit" / SESSION).exists()
    assert f"Session {SESSION} was deleted, so no label is kept." in (
        made.out.getvalue()
    )


def test_a_session_deleted_just_after_the_look_again_leaves_no_packet(
    tmp_path: Path,
) -> None:
    # The label is kept, as the session was there when it was looked at
    # again, and the delete removes the packet that was written before.
    made = audit(tmp_path, "r")
    made.log = _DeletedAfter(made.loop.log, made.store / "audit" / SESSION, 3)  # type: ignore[assignment]
    assert made.run() == 0
    assert len(made.labels()) == 1
    assert not (made.store / "audit" / SESSION).exists()


class _StartedAgain:
    """A log whose session is deleted and run again under the same id while you look.

    The events come back at new places in the log, as places are never
    used twice, once the audit has gathered the runs.
    """

    def __init__(self, log: EventLog) -> None:
        self._log = log
        self._reads = 2

    async def tail(self, after_pos: int, limit: int) -> tuple[Event, ...] | Failure:
        self._reads -= 1
        if self._reads >= 0:
            return await self._log.tail(after_pos, limit)
        events = await self._log.tail(0, 1_000)
        assert not isinstance(events, Failure)
        moved = [replace(event, pos=event.pos + 1_000) for event in events]
        return tuple(event for event in moved if event.pos > after_pos)[:limit]


def test_a_session_deleted_and_started_again_under_its_id_keeps_no_label(
    tmp_path: Path,
) -> None:
    made = audit(tmp_path, "r")
    made.log = _StartedAgain(made.loop.log)  # type: ignore[assignment]
    assert made.run() == 0
    assert made.labels() == []
    assert not (made.store / "audit" / SESSION).exists()
    assert f"Session {SESSION} was deleted, so no label is kept." in (
        made.out.getvalue()
    )


class _OneAtATime:
    """A log that gives one event at a time, as a log may give fewer than asked."""

    def __init__(self, log: EventLog) -> None:
        self._log = log

    async def tail(self, after_pos: int, limit: int) -> tuple[Event, ...] | Failure:
        return await self._log.tail(after_pos, 1)


def test_the_runs_are_gathered_however_few_events_each_read_gives(
    tmp_path: Path,
) -> None:
    made = audit(tmp_path, "r")
    made.log = _OneAtATime(made.loop.log)  # type: ignore[assignment]
    assert made.run() == 0
    assert len(made.labels()) == 1


def test_files_a_kill_left_that_no_label_names_are_removed_first(
    tmp_path: Path,
) -> None:
    made = audit(tmp_path, "r")
    assert made.run() == 0
    (label,) = made.labels()
    folder = made.store / "audit" / SESSION
    # A packet written just before a kill, and the new file of another.
    (folder / "run-x.txt").write_text("Made-up packet.\n")
    (folder / ".run-y.txt.new").write_text("Made-up packet.\n")
    # The packet of a session deleted while the audit was killed.
    (made.store / "audit" / "sess-gone").mkdir()
    (made.store / "audit" / "sess-gone" / "run-z.txt").write_text("Made-up.\n")
    (made.store / "audit" / "sess-empty").mkdir()
    assert made.run() == 0
    assert sorted(os.listdir(made.store / "audit")) == [SESSION]
    assert [path.relative_to(made.store).as_posix() for path in folder.iterdir()] == [
        label.body.packet
    ]


class _Unwritable(InMemoryLedger):
    async def append(self, row: LedgerRow) -> Failure:  # type: ignore[override]
        return Failure(
            kind="unavailable",
            effect="none",
            message="The made-up ledger could not be written.",
            source="test",
        )


def test_a_label_the_ledger_cannot_take_leaves_no_packet_and_is_said(
    tmp_path: Path,
) -> None:
    made = audit(tmp_path, "r")
    made.ledger = _Unwritable()
    assert made.run() == 1
    assert made.errors.getvalue() == (
        "The made-up ledger could not be written. 0 labels were kept.\n"
    )
    assert not (made.store / "audit" / SESSION).exists()


def test_a_label_waits_while_another_is_kept(tmp_path: Path) -> None:
    # The app keeps a label under the same lock: the audit waits for it,
    # and then keeps its own.
    made = audit(tmp_path, "r")
    folder = made.store / "audit-lock"
    folder.mkdir(parents=True)
    held = os.open(folder / "lock", os.O_RDWR | os.O_CREAT, 0o600)
    fcntl.flock(held, fcntl.LOCK_EX)

    async def scenario() -> tuple[int, int]:
        audit_run = asyncio.create_task(label_runs(made.parts()))
        await asyncio.sleep(0.2)
        rows = await made.ledger.rows()
        assert not isinstance(rows, Failure)
        kept_while_held = len(rows)
        os.close(held)
        return await audit_run, kept_while_held

    assert asyncio.run(scenario()) == (0, 0)
    assert len(made.labels()) == 1


class _LabelledMeanwhile(InMemoryLedger):
    """A ledger that gets another label of the run between the look and the keep.

    Its packet is written first, as the app writes it.
    """

    def __init__(self, label: AuditRow, packet: Path) -> None:
        super().__init__()
        self._label: AuditRow | None = label
        self._packet = packet
        self._reads = 0

    async def rows(self) -> Sequence[LedgerRow] | Failure:
        self._reads += 1
        if self._reads == 2 and self._label is not None:
            self._packet.parent.mkdir(parents=True)
            self._packet.write_text("shown in the app")
            assert await self.append(self._label) is None
            self._label = None
        return await super().rows()


def test_a_run_labelled_elsewhere_meanwhile_keeps_that_label_and_its_packet(
    tmp_path: Path,
) -> None:
    made = audit(tmp_path, "r")
    other = audited(made.run_id(), session_id=SESSION, answer="wrong")
    packet = made.store / other.body.packet
    made.ledger = _LabelledMeanwhile(other, packet)
    assert made.run() == 0
    assert made.labels() == [other]
    assert packet.read_text() == "shown in the app"
    assert (
        f"Run {made.run_id()} was labelled wrong already, as a label is given once,"
        " so this one is not kept." in made.out.getvalue()
    )


def test_a_week_with_10_labels_of_its_sample_shows_no_more(tmp_path: Path) -> None:
    made = audit(tmp_path, "r")
    for number in range(10):
        label = audited(f"other-run-{number}", week=WEEK, at=utc_text(made.clock.now()))
        assert asyncio.run(made.ledger.append(label)) is None
    assert made.run() == 0
    assert made.out.getvalue() == (
        "No run that passed in the last 7 days is left to label.\n"
    )


def test_labels_given_outside_the_sample_leave_its_10_places(tmp_path: Path) -> None:
    made = audit(tmp_path, "r")
    for number in range(10):
        label = audited(
            f"other-run-{number}", at=utc_text(made.clock.now()), sampled=False
        )
        assert asyncio.run(made.ledger.append(label)) is None
    assert made.run() == 0
    assert len(made.labels()) == 11


@pytest.mark.parametrize("answer", ["r", "w"])
def test_the_packet_is_the_text_shown_for_the_run(tmp_path: Path, answer: str) -> None:
    made = audit(tmp_path, answer)
    assert made.run() == 0
    packet = (made.store / made.labels()[0].body.packet).read_text()
    shown = made.out.getvalue()
    start = shown.index(packet)
    assert shown[start + len(packet) :].startswith("\nRight, wrong or skip? [r/w/s]\n")


def test_the_command_labels_a_run_of_the_store_and_reports_it(
    tmp_path: Path,
    tmp_path_factory: pytest.TempPathFactory,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # The run's events, moved to an hour ago, in a real store on the drive.
    hour_ago = utc_text(datetime.now(UTC) - timedelta(hours=1))
    events = asyncio.run(ran_once().log.read(SESSION, 0))
    assert not isinstance(events, Failure)
    saved(tmp_path, [replace(event, at=hour_ago) for event in events])
    state = tmp_path / "store" / "state.db"
    before = state.read_bytes()
    # A home of its own, outside the settings file's folder.
    monkeypatch.setenv("HOME", str(tmp_path_factory.mktemp("home")))
    monkeypatch.setattr("sys.stdin", io.StringIO("w\n"))
    path = settings(tmp_path)
    assert main(["--config", path, "audit"]) == 0
    out, errors = capsys.readouterr()
    assert errors == ""
    assert "Kept 1 labels." in out
    # Read only: the store's file is as it was.
    assert state.read_bytes() == before
    (packet,) = (tmp_path / "store" / "audit" / SESSION).iterdir()
    assert QUESTION in packet.read_text()
    assert main(["--config", path, "audit", "report"]) == 0
    assert capsys.readouterr().out.startswith(
        "All weeks: 1 wrong of 1: 100.0%, Wilson 95% 20.7% to 100.0%\n"
    )


def test_the_command_with_no_store_says_so(
    tmp_path: Path,
    tmp_path_factory: pytest.TempPathFactory,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # A home of its own, outside the settings file's folder.
    monkeypatch.setenv("HOME", str(tmp_path_factory.mktemp("home")))
    assert main(["--config", settings(tmp_path), "audit"]) == 1
    assert capsys.readouterr().err == (
        f"There is no store at {tmp_path / 'store' / 'state.db'}.\n"
    )


async def _blobs_copied(loop: Loop, events: Sequence[Event], folder: Path) -> None:
    store = FileBlobStore(folder, FakeClock(), 1 << 24)
    for event in events:
        listed = event.payload.get("blobs")
        for plain in listed if isinstance(listed, list) else []:
            handle = from_stored(BlobHandle, plain)
            data = await loop.blobs.get(handle)
            assert not isinstance(data, Failure), data
            assert await store.put(data, handle.media_type) == handle


def test_deleting_a_session_removes_its_packets_and_keeps_its_labels(
    tmp_path: Path,
    tmp_path_factory: pytest.TempPathFactory,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    hour_ago = utc_text(datetime.now(UTC) - timedelta(hours=1))
    loop = ran_once()
    events = asyncio.run(loop.log.read(SESSION, 0))
    assert not isinstance(events, Failure)
    saved(tmp_path, [replace(event, at=hour_ago) for event in events])
    # The export reads every blob the session's events name.
    asyncio.run(_blobs_copied(loop, events, tmp_path / "store" / "blobs"))
    monkeypatch.setenv("HOME", str(tmp_path_factory.mktemp("home")))
    monkeypatch.setattr("sys.stdin", io.StringIO("r\n"))
    path = settings(tmp_path)
    assert main(["--config", path, "audit"]) == 0
    assert (tmp_path / "store" / "audit" / SESSION).is_dir()
    out = tmp_path_factory.mktemp("export") / "sess"
    assert (
        main(["--config", path, "store", "delete", SESSION, "--export-to", str(out)])
        == 0
    )
    assert f"Deleted session {SESSION}" in capsys.readouterr().out
    assert not (tmp_path / "store" / "audit" / SESSION).exists()
    assert main(["--config", path, "audit", "report"]) == 0
    assert capsys.readouterr().out.startswith("All weeks: 0 wrong of 1: 0.0%")


def test_a_label_keeps_the_run_s_reasons_for_a_second_look_and_its_place() -> None:
    run = AuditedRun(
        session_id=SESSION,
        run_id="run-1",
        ended_at="2026-11-25T10:00:00.000Z",
        end_pos=9,
        first_message="A made-up question.",
        reply="Made-up reply.",
        verdict=PASS,
        reply_seqs=(4,),
        second_look=("near_limit", "ran_late"),
    )
    made = LabelMade("row-1", "2026-11-26T07:00:00.000Z", "abc", WEEK, sampled=False)
    row = label_row(run, "wrong", b"Made-up packet.", made)
    assert (row.body.second_look, row.body.sampled) == (
        ("near_limit", "ran_late"),
        False,
    )
    assert row.body.packet_hash == hashlib.sha256(b"Made-up packet.").hexdigest()
