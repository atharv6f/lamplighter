"""`lamplighter audit`: show you the week's sample of runs that passed, and label them.

It runs beside the service: it reads the store only, through SQLite in
read-only mode, and writes only the packets, which are files in the
store's `audit` folder, and the bench's ledger. Each packet is written
before the session is read again, so a delete of the session that runs at
the same moment either removes the packet or is seen here, in every order.
A kill between the two leaves a packet that no label names, and the next
audit removes it before it shows anything.
"""

import contextlib
import hashlib
import os
import stat
from collections.abc import Callable, Set
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import Literal, TextIO

from lamplighter.adapters import flush_folder, shown, write_flushed
from lamplighter.app.code_revision import code_revision
from lamplighter.app.single_instance import lock_store
from lamplighter.core import (
    PassedRun,
    PassedRuns,
    audit_sample,
    changes_of_replies,
    iso_week,
    packet_text,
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
_WINDOW = timedelta(days=7)
_QUESTION = "Right, wrong or skip? [r/w/s]"
_ANSWERS: dict[str, Answer | Literal["skip"]] = {
    "r": "right",
    "w": "wrong",
    "s": "skip",
}
ANOTHER_AUDIT = "Another audit is running. Finish that one first."
# Beside `audit/`, not in it, as a session's folder there could have any name
# the lock's could.
_LOCK_FOLDER = "audit-lock"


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
    """Show each run of this week's sample, and keep a label for each you answer.

    The audit folder has a lock of its own, so two audits never write the
    packet of one run at once.
    """
    held = lock_store(parts.store_dir / _LOCK_FOLDER)
    if held is None:
        return parts.refuse(ANOTHER_AUDIT)
    try:
        return await _label_sample(parts)
    finally:
        os.close(held)


async def _label_sample(parts: LabelParts) -> int:
    rows = await parts.ledger.rows()
    if isinstance(rows, Failure):
        return parts.refuse(rows.message)
    labels = [row.body for row in rows if isinstance(row, AuditRow)]
    left = _remove_unnamed(parts.store_dir, {label.packet for label in labels})
    if left is not None:
        return parts.refuse(left.message)
    labelled = {(label.session_id, label.run_id) for label in labels}
    now = parts.clock.now()
    week = iso_week(now.date())
    runs = await _passed_since(parts.log, utc_text(now - _WINDOW))
    if isinstance(runs, Failure):
        return parts.refuse(runs.message)
    sample = audit_sample(runs, labelled, week)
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


async def _passed_since(log: EventLog, since: str) -> list[PassedRun] | Failure:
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
    parts: LabelParts, run: PassedRun, week: str
) -> int | None | Failure:
    """Show the run and keep your label: 1 when kept, 0 when not, None to stop."""
    effects = await parts.effects.effects_of(run.session_id)
    if isinstance(effects, Failure):
        return effects
    changes = changes_of_replies(set(run.reply_seqs), effects)
    text = shown(packet_text(run, changes))
    print(text, file=parts.out)
    answer = _answer(parts)
    if answer is None:
        return None
    if answer == "skip":
        return 0
    return await _keep(parts, run, week, answer, text.encode("utf-8"))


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
    parts: LabelParts, run: PassedRun, week: str, answer: Answer, packet: bytes
) -> int | Failure:
    """Write the packet, read the session again, and only then append the label."""
    relative = audit_packet(run.session_id, run.run_id)
    path = parts.store_dir / relative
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
    end = await parts.log.tail(run.end_pos - 1, 1)
    if isinstance(end, Failure) or not end or end[0].pos != run.end_pos:
        _remove_packet(path)
        if isinstance(end, Failure):
            return end
        print(
            f"Session {run.session_id} was deleted, so no label is kept.",
            file=parts.out,
        )
        return 0
    appended = await parts.ledger.append(
        _row(parts, run, week, answer, relative, packet)
    )
    if appended is not None:
        _remove_packet(path)
        return appended
    return 1


def _row(
    parts: LabelParts,
    run: PassedRun,
    week: str,
    answer: Answer,
    relative: str,
    packet: bytes,
) -> AuditRow:
    verdict = run.verdict
    return AuditRow(
        kind="audit",
        row_id=parts.ids.new_id(),
        at=utc_text(parts.clock.now()),
        experiment="",
        config_ids=(),
        code_revision=code_revision(parts.root),
        body=AuditBody(
            week=week,
            session_id=run.session_id,
            run_id=run.run_id,
            check_id=verdict.check_id,
            check_hash=verdict.check_hash,
            strength=verdict.strength,
            answer=answer,
            packet=relative,
            packet_hash=hashlib.sha256(packet).hexdigest(),
        ),
    )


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
