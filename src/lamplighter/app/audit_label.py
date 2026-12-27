"""`lamplighter audit`: show you the week's sample of runs that passed, and label them.

It runs beside the service: it reads the store only, through SQLite in
read-only mode, and writes only the packets, which are files in the
store's `audit` folder, and the bench's ledger. Each packet is written
before the session is read again, so a delete of the session that runs at
the same moment is seen here, and the packet removed. A delete that comes
later leaves the packet until the session is emptied.
A kill between the two leaves a packet that no label names, and the next
audit removes it before it shows anything.

The app labels runs too, through the service, with the same steps here.
Each label, and the tidy of the audit folder, holds the audit's lock, so
a tidy never removes the packet of a label being kept.
"""

import asyncio
import contextlib
import fcntl
import hashlib
import os
import stat
from collections.abc import AsyncGenerator, Callable, Set
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import Literal, TextIO

from lamplighter.adapters import flush_folder, shown, write_flushed
from lamplighter.app.code_revision import code_revision
from lamplighter.core import (
    AuditedRun,
    PassedRuns,
    changes_of_replies,
    iso_week,
    packet_text,
    week_left,
)
from lamplighter.ports import (
    AUDIT_FOLDER,
    Answer,
    AuditBody,
    AuditRow,
    Clock,
    EffectLedger,
    EventLog,
    ExperimentLedger,
    Failure,
    IdSource,
    audit_packet,
    utc_text,
)

# Events read at a time. A run's texts are kept only until its end.
_BATCH = 1_000
AUDIT_WINDOW = timedelta(days=7)
_QUESTION = "Right, wrong or skip? [r/w/s]"
_ANSWERS: dict[str, Answer | Literal["skip"]] = {
    "r": "right",
    "w": "wrong",
    "s": "skip",
}
# Beside `audit/`, not in it, as a session's folder there could have any name
# the lock's could.
AUDIT_LOCK_FOLDER = "audit-lock"
# How long to wait between tries of the audit's lock. Each hold is one
# label's few file writes, so the wait is short.
_LOCK_TRY_S = 0.02


@dataclass(frozen=True, slots=True)
class LabelledBefore:
    """The run had a label already, which stands, as a label is never changed."""

    answer: Answer


@dataclass(frozen=True, slots=True)
class LabelParts:
    """What labelling is built from. A test gives its own.

    `log` and `effects` read the store, and `store_dir` holds the packets
    under `audit/`. `root` is the checkout, whose commit a label names,
    and `ask` reads your answer, one line, or "" once your input ends.
    """

    log: EventLog
    effects: EffectLedger
    store_dir: Path
    ledger: ExperimentLedger
    clock: Clock
    ids: IdSource
    root: Path
    ask: Callable[[], str]
    out: TextIO
    errors: TextIO

    def refuse(self, message: str) -> int:
        """Print why the command stops, and give its exit code."""
        print(message, file=self.errors)
        return 1


async def label_runs(parts: LabelParts) -> int:
    """Show each run of this week's sample left to label, and keep each label you give.

    The audit folder is tidied first, under the audit's lock, of packets a
    kill left. Each label takes the lock again, so the app may label runs
    while you do, and a run labelled there is never labelled again here.
    """
    labels = await tidied(parts.ledger, parts.store_dir)
    if isinstance(labels, Failure):
        return parts.refuse(labels.message)
    now = parts.clock.now()
    week = iso_week(now.date())
    runs = await passed_since(parts.log, utc_text(now - AUDIT_WINDOW))
    if isinstance(runs, Failure):
        return parts.refuse(runs.message)
    sample = week_left(runs, labels, week)
    if not sample:
        print("No run that passed in the last 7 days is left to label.", file=parts.out)
        return 0
    print(f"{len(sample)} runs that passed, to label for {week}.", file=parts.out)
    kept = 0
    for run in sample:
        outcome = await _label_one(parts, run, week)
        if isinstance(outcome, Failure):
            return parts.refuse(f"{outcome.message} {kept} labels were kept.")
        if outcome is None:
            break
        kept += outcome
    print(
        f"Kept {kept} labels. To see the rate: lamplighter audit report", file=parts.out
    )
    return 0


async def passed_since(log: EventLog, since: str) -> list[AuditedRun] | Failure:
    """Give the runs that passed and ended at `since`, a saved time, or later."""
    gathered = PassedRuns(since)
    after = 0
    while True:
        events = await log.tail(after, _BATCH)
        if isinstance(events, Failure):
            return events
        if not events:
            return gathered.runs
        for event in events:
            gathered.count(event)
        after = events[-1].pos


async def _label_one(
    parts: LabelParts, run: AuditedRun, week: str
) -> int | None | Failure:
    """Show the run and keep your label: 1 when kept, 0 when not, None to stop."""
    text = await shown_packet(parts.effects, run)
    if isinstance(text, Failure):
        return text
    print(text, file=parts.out)
    answer = _answer(parts)
    if answer is None:
        return None
    if answer == "skip":
        return 0
    return await _keep(parts, run, week, answer, text.encode("utf-8"))


async def shown_packet(effects: EffectLedger, run: AuditedRun) -> str | Failure:
    """Give the text shown of the run, which its label's packet keeps.

    Each control character in it is written as an escape, so no text of
    the run can move a terminal's cursor or hide a line.
    """
    found = await effects.effects_of(run.session_id)
    if isinstance(found, Failure):
        return found
    return shown(packet_text(run, changes_of_replies(set(run.reply_seqs), found)))


def _answer(parts: LabelParts) -> Answer | Literal["skip"] | None:
    """Ask until you answer r, w or s. None when your input ends first."""
    while True:
        print(_QUESTION, file=parts.out)
        line = parts.ask()
        if not line:
            return None
        answer = _ANSWERS.get(line.strip().lower())
        if answer is not None:
            return answer


async def _keep(
    parts: LabelParts, run: AuditedRun, week: str, answer: Answer, packet: bytes
) -> int | Failure:
    """Keep your label of a run of the sample: 1 when kept, 0 when its session went."""
    made = LabelMade(
        row_id=parts.ids.new_id(),
        at=utc_text(parts.clock.now()),
        code_revision=code_revision(parts.root),
        week=week,
        sampled=True,
    )
    row = label_row(run, answer, packet, made)
    kept = await kept_held(parts.log, parts.ledger, parts.store_dir, row, run, packet)
    if isinstance(kept, Failure):
        return kept
    if isinstance(kept, LabelledBefore):
        print(
            f"Run {run.run_id} was labelled {kept.answer} already, as a label"
            " is given once, so this one is not kept.",
            file=parts.out,
        )
        return 0
    if not kept:
        print(
            f"Session {run.session_id} was deleted, so no label is kept.",
            file=parts.out,
        )
    return int(kept)


@contextlib.asynccontextmanager
async def audit_held(store_dir: Path) -> AsyncGenerator[None]:
    """Hold the audit's lock, waiting for it in short sleeps, never in a thread.

    A thread blocked on the lock would take it after a cancel of its
    caller, and hold it until the process ended. Raises OSError when the
    lock cannot be made or opened.
    """
    folder = store_dir / AUDIT_LOCK_FOLDER
    folder.mkdir(mode=stat.S_IRWXU, parents=True, exist_ok=True)
    lock = os.open(folder / "lock", os.O_RDWR | os.O_CREAT, 0o600)
    try:
        while not _locked(lock):
            await asyncio.sleep(_LOCK_TRY_S)
        yield
    finally:
        os.close(lock)


def _locked(lock: int) -> bool:
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return False
    return True


async def tidied(
    ledger: ExperimentLedger, store_dir: Path
) -> list[AuditBody] | Failure:
    """Remove the packets no label names, under the audit's lock, and give every label.

    The labels are read under the lock too, so a label kept just before
    keeps its packet.
    """
    try:
        async with audit_held(store_dir):
            rows = await ledger.rows()
            if isinstance(rows, Failure):
                return rows
            labels = [row.body for row in rows if isinstance(row, AuditRow)]
            left = _remove_unnamed(store_dir, {label.packet for label in labels})
    except OSError as error:
        return audit_lock_failure(store_dir, error)
    return left if left is not None else labels


async def kept_held(
    log: EventLog,
    ledger: ExperimentLedger,
    store_dir: Path,
    row: AuditRow,
    run: AuditedRun,
    packet: bytes,
) -> bool | LabelledBefore | Failure:
    """Keep the label as `keep_label` does, holding the audit's lock for it."""
    try:
        async with audit_held(store_dir):
            return await keep_label(log, ledger, store_dir, row, run, packet)
    except OSError as error:
        return audit_lock_failure(store_dir, error)


def audit_lock_failure(store_dir: Path, error: OSError) -> Failure:
    """Give the failure of an audit's lock that could not be made or taken."""
    return Failure(
        kind="unavailable",
        effect="none",
        message=(
            f"The audit's lock in {store_dir / AUDIT_LOCK_FOLDER} could not be"
            f" taken: {error.strerror}."
        ),
        source="audit",
    )


@dataclass(frozen=True, slots=True)
class LabelMade:
    """When and where a label is given: its row's id and time, the code, the week.

    `sampled` says the run is of the week's sample.
    """

    row_id: str
    at: str
    code_revision: str
    week: str
    sampled: bool


def label_row(
    run: AuditedRun, answer: Answer, packet: bytes, made: LabelMade
) -> AuditRow:
    """Give the ledger's row of your label of the run, shown as `packet`."""
    verdict = run.verdict
    return AuditRow(
        kind="audit",
        row_id=made.row_id,
        at=made.at,
        experiment="",
        config_ids=(),
        code_revision=made.code_revision,
        body=AuditBody(
            week=made.week,
            session_id=run.session_id,
            run_id=run.run_id,
            check_id=verdict.check_id,
            check_hash=verdict.check_hash,
            strength=verdict.strength,
            answer=answer,
            packet=audit_packet(run.session_id, run.run_id),
            packet_hash=hashlib.sha256(packet).hexdigest(),
            sampled=made.sampled,
            second_look=run.second_look,
        ),
    )


async def keep_label(
    log: EventLog,
    ledger: ExperimentLedger,
    store_dir: Path,
    row: AuditRow,
    run: AuditedRun,
    packet: bytes,
) -> bool | LabelledBefore | Failure:
    """Write the packet, read the session again, and only then append the label.

    True when the label is kept, and False when the run's session was
    deleted, which keeps nothing. A run labelled already keeps its label
    and its packet, which this one's would write over. Hold the audit's
    lock, so no other label of the run is kept in between.
    """
    rows = await ledger.rows()
    if isinstance(rows, Failure):
        return rows
    body = row.body
    for one in rows:
        if isinstance(one, AuditRow) and (
            (one.body.session_id, one.body.run_id) == (body.session_id, body.run_id)
        ):
            return LabelledBefore(one.body.answer)
    path = store_dir / body.packet
    try:
        _write_packet(path, packet)
    except OSError as error:
        return Failure(
            kind="unavailable",
            effect="none",
            message=f"The packet {path} could not be written: {error.strerror}.",
            source="audit",
        )
    # Read by its place in the log, which no event of a session deleted and
    # started again under the same id can take.
    end = await log.tail(run.end_pos - 1, 1)
    if isinstance(end, Failure) or not end or end[0].pos != run.end_pos:
        _remove_packet(path)
        return end if isinstance(end, Failure) else False
    appended = await ledger.append(row)
    if appended is not None:
        _remove_packet(path)
        return appended
    return True


def _write_packet(path: Path, packet: bytes) -> None:
    """Write the packet whole by a new file and a rename, forced to the drive."""
    path.parent.mkdir(mode=stat.S_IRWXU, parents=True, exist_ok=True)
    new = path.with_name(f".{path.name}.new")
    write_flushed(new, packet, os.O_TRUNC)
    os.replace(new, path)
    flush_folder(path.parent)
    flush_folder(path.parent.parent)


def _remove_unnamed(store_dir: Path, named: Set[str]) -> Failure | None:
    """Remove each file under `audit/` that no label names, and each folder left empty.

    `named` holds the packets' paths as labels give them. A new file that
    a kill left goes too, and the session of a packet left may have been
    deleted since. This runs under the audit's lock, so no packet of this
    audit is in the middle of being written.
    """
    audit = store_dir / AUDIT_FOLDER
    try:
        for file in audit.glob("*/*"):
            if file.relative_to(store_dir).as_posix() not in named:
                file.unlink(missing_ok=True)
        for folder in audit.glob("*"):
            with contextlib.suppress(OSError):
                # It is not empty while it holds a packet a label names.
                folder.rmdir()
    except OSError as error:
        return Failure(
            kind="unavailable",
            effect="none",
            message=f"The audit folder {audit} could not be tidied: {error.strerror}.",
            source="audit",
        )
    return None


def _remove_packet(path: Path) -> None:
    """Remove a packet no label names, and its session's folder once it is empty.

    The folder may have been made again by this packet after a delete of
    the session removed it, and an empty one would keep the session's name.
    """
    path.unlink(missing_ok=True)
    with contextlib.suppress(OSError):
        # It is not empty while it holds another run's packet, which stays.
        path.parent.rmdir()
