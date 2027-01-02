"""A job's run: the brief put in the inbox, and how its occurrence settles.

Every function here is pure: the service reads the ledger, the inbox, the
log and the outbox, and writes what these give.
"""

import dataclasses
import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

from lamplighter.core.attempts import attempt_of
from lamplighter.core.event_types import (
    APPROVAL_EXPIRED,
    CHECK_VERDICT,
    REPLY_READY,
    TOOL_RESULT,
)
from lamplighter.core.job_ending import END_JOB, words_that_end
from lamplighter.core.look_ending import END_LOOK, look_said, why_failed
from lamplighter.core.progress_text import open_run_id
from lamplighter.core.put_aside import FOLLOW_UP
from lamplighter.core.run_view import view_of
from lamplighter.core.shown_time import clock_time
from lamplighter.ports import (
    JOBS_CHANNEL,
    NOTHING_NEW,
    RUN_END,
    RUN_STARTED,
    WAKE_CHECKED,
    ArrivedMail,
    CameBefore,
    Event,
    Failure,
    Inbound,
    OccurrenceMode,
    OccurrenceRow,
    OccurrenceState,
    Outbound,
    OutboxRow,
    RepairOf,
    ScheduledJob,
    Sender,
    SendLine,
    WorkspaceAsk,
    WorkspaceInfo,
    WorkspaceRequest,
    check_id_of_tests,
    closed_out_id,
    job_from_json,
    job_notice_out_id,
    job_workspace_id,
    out_id_for,
    sign_in_wait_reason,
    told_text,
    workspace_notice_out_id,
)

# How many repairs a job's failed check may start, so an occurrence has
# three attempts at most.
MAX_REPAIRS = 2
# The sender of every job's brief: the service itself, which you set up.
JOB_SENDER = Sender(id="jobs", verified=True)
# The refusal of a job's time when no config is in use, so its run could
# not start, and the words of its notice after "not run, because".
NO_CONFIG_REASON = "no_config"
NO_CONFIG_WHY = (
    "no settings are in use yet: finish setting Lamplighter up in the app, or type"
    " lamplighter config use at the Mac"
)

# How the line before a brief begins.
_FIRST_WORDS = "[Scheduled job "
_AGREED = (
    " The person agreed to this job when they set it up, so reading, drafts, and files"
    " and commands in the work folder need no yes now."
)


@dataclass(frozen=True, slots=True)
class Settled:
    """The state an occurrence moves to, with its reason."""

    state: OccurrenceState
    reason: str | None


@dataclass(frozen=True, slots=True)
class Repair:
    """The occurrence stays as it is, and its next repair's brief is put.

    `attempt` is the repair's, 1 or 2, and `verdict_seq` the seq of the
    failed verdict it answers.
    """

    attempt: int
    verdict_seq: int


def job_of(row: OccurrenceRow) -> ScheduledJob:
    """Give the job a row was written for, as it was then."""
    return job_from_json(row.job_json)


def refusal_notice(row: OccurrenceRow, reason: str, why: str) -> Outbound:
    """Give the notice that the job of `row` was not run at its time, because `why`.

    Its id comes from the row's key and `reason`, so a notice put again
    after a kill is kept once, and the outbox alone says which refusal
    was told.
    """
    return _notice(row, row.key, "not run", reason, why)


def repair_refusal_notice(
    row: OccurrenceRow, attempt: int, reason: str, why: str
) -> Outbound:
    """Give the notice that repair `attempt` of the job of `row` was not run.

    Its id comes from that repair's key, so a repair that ran after all
    is never taken for the one refused.
    """
    return _notice(
        row, repair_key(row, attempt), f"repair {attempt} not run", reason, why
    )


def _notice(row: OccurrenceRow, key: str, what: str, reason: str, why: str) -> Outbound:
    job = job_of(row)
    due = clock_time(datetime.fromisoformat(row.due_at), ZoneInfo(job.zone))
    session_id = row.session_id or ""
    return Outbound(
        out_id=job_notice_out_id(session_id, key, reason),
        session_id=session_id,
        kind="notice",
        text=f"{_called(job)}, due {due}: {what}, because {why}.",
    )


def _called(job: ScheduledJob) -> str:
    # You know a check by its name in its chat, and have never seen its id.
    if job.watch is None:
        return f"Job {job.id}"
    return f"The check {json.dumps(job.name, ensure_ascii=False)}"


def repair_key(row: OccurrenceRow, attempt: int) -> str:
    """Give the native id of the brief of repair `attempt` of `row`'s occurrence."""
    return f"{row.key}#repair-{attempt}"


def job_ask(job: ScheduledJob, workspaces: Sequence[WorkspaceInfo]) -> WorkspaceAsk:
    """Give the copy a coding job's occurrence asks for, in code mode.

    `workspaces` are every copy's, discarded ones included: the job's
    generation is the number of its copies discarded so far, so the next
    occurrence after a discard asks for a new copy and never revives one.
    """
    if job.code is None:
        raise ValueError("only a coding job asks for a copy")
    generation = sum(
        1 for info in workspaces if info.state == "discarded" and info.job == job.id
    )
    request = WorkspaceRequest(
        repo=job.code,
        base=job.base,
        head=None,
        mode="code",
        pull=None,
        kept_here=job.kept_here,
        head_is_own=True,
        job=job.id,
    )
    workspace_id = job_workspace_id(
        job.id, job.code, job.base, job.kept_here, generation
    )
    return WorkspaceAsk(workspace_id, request)


def job_inbound(
    row: OccurrenceRow, ask: WorkspaceAsk | None, before: CameBefore | None = None
) -> Inbound:
    """Give the inbox row that starts a claimed occurrence's run.

    Its native id is the occurrence's key, so a start that puts it again
    after a kill puts the same row, which the inbox keeps once. `ask` is
    the copy a coding job works in, which the row carries, or None. `before`
    is what the run is told of the job's past. A job that works by a skill
    names it as a message you pick a skill for does.
    """
    if row.session_id is None or row.mode is None:
        raise ValueError("only a claimed occurrence starts a run")
    job = job_of(row)
    return Inbound(
        channel=JOBS_CHANNEL,
        native_id=row.key,
        conversation=row.session_id,
        sender=JOB_SENDER,
        kind="message",
        text=f"{first_line(row, job, ask)}\n{told_text(job)}",
        sent_at=row.due_at,
        received_at=row.claimed_at,
        outside=job.outside,
        kept_here=job.kept_here,
        workspace=ask,
        on_this_mac=row.on_this_mac,
        skill=job.skill,
        before=before,
        look=job.watch is not None,
    )


def repair_inbound(
    row: OccurrenceRow, repair: Repair, before: CameBefore | None = None
) -> Inbound:
    """Give the inbox row that starts a repair of a claimed occurrence's run.

    Its native id is the occurrence's key and the repair's attempt, so
    settling again after a kill puts the same row, which the inbox keeps
    once. It is seen when the occurrence was claimed, as its first
    attempt's row is, so the reply's stamp says on time or catch-up alike.
    Only a job that waited for a sign-in differs: its first row says when it
    started, and that it was late. `before` is what its first attempt was told
    of the job's past.
    """
    # A repair is a run in the job's session, which keeps the copy its
    # first run asked for, so its row asks for none.
    first = job_inbound(row, None, before)
    job = job_of(row)
    due = _local(row.due_at, job)
    # A coding job is judged by its repository's tests, never by a check
    # of its own.
    check = job.check if job.code is None else check_id_of_tests(job.code)
    line = (
        f"[Repair {repair.attempt} of {MAX_REPAIRS} for scheduled job {job.id},"
        f" due {due:%Y-%m-%d %H:%M} {job.zone}. The check {check} failed on"
        f" the last attempt.{mail_words(row.mail)} Its evidence, the last reply and"
        " what is already done"
        " follow this message. Do what the brief asks that is still missing or"
        " wrong. What is already done still stands, so don't do it a second time."
        " The same check will judge all that was done.]"
    )
    return dataclasses.replace(
        first,
        native_id=repair_key(row, repair.attempt),
        text=f"{line}\n{told_text(job)}",
        repair=RepairOf(repair.attempt, repair.verdict_seq),
    )


def first_line(row: OccurrenceRow, job: ScheduledJob, ask: WorkspaceAsk | None) -> str:
    """Give the line before a job's brief: what runs, when, and that nobody watches.

    One that new email started names each new message by its id, and holds no
    word of any: a mail is text from outside, and this line is the harness's own.
    A coding job's line also names its repository and copy, from `ask`. One that
    is over when something holds says what, until you keep it going on that.
    """
    due = _local(row.due_at, job)
    run_at = _local(row.claimed_at, job)
    started = f"due {due:%Y-%m-%d %H:%M} {job.zone}, run at {run_at:%H:%M}"
    mode = _mode_words(row.mode or "on_time")
    if row.mail:
        mode = "because new email came"
    coding = ""
    if ask is not None and ask.request is not None:
        coding = f" Coding in {ask.request.repo}, workspace {ask.workspace_id}."
    over = ""
    ends_it = words_that_end(job)
    if ends_it is not None:
        # Only the person ends the job, so its run says that it is time.
        says_it = END_JOB if job.watch is None else END_LOOK
        over = (
            f" The job is over when this holds: {ends_it}. If it holds now,"
            f" set over in {says_it}, and the person is asked to end it."
        )
    # The command tool's own text says that a use of git waits for a yes.
    # A check's look only reads, and has no folder and no command to be told of.
    acts = job.watch is None and job.permission_mode == "auto"
    agreed = _AGREED if acts else ""
    return (
        f"{_FIRST_WORDS}{job.id}, {started} {mode}.{mail_words(row.mail)} Nobody is"
        f" watching.{coding}{agreed}{_places_words(job.sends)}{over}]"
    )


def _places_words(places: Sequence[SendLine]) -> str:
    # The brief may say "Mira" alone, and a run knows no address it wasn't told.
    if not places:
        return ""
    told = "; ".join(
        f"{line.tool} to {_place_words(line)}, {line.most} in a run" for line in places
    )
    return f" The places it may send to: {told}."


def _place_words(line: SendLine) -> str:
    return line.to if line.name == line.to else f"{line.name} ({line.to})"


def mail_words(mail: Sequence[ArrivedMail]) -> str:
    """Give which new messages started a run, by account and id, or an empty text."""
    return "".join(map(_arrived_words, mail))


def _arrived_words(mail: ArrivedMail) -> str:
    before = ""
    if mail.more:
        before = (
            f" About {mail.more} more came before these: find them with a search if"
            " the brief is about every new one."
        )
    return (
        f" New messages in {mail.account}, oldest first, by id:"
        f" {', '.join(mail.ids)}. Read each by its id with that account's"
        f" tools.{before}"
    )


def brief_alone(text: str) -> str:
    """Give a job's brief as you wrote it, from the text its run is given.

    The line before it is for the model: you are shown the job's name and its
    times already. A repair's text is kept whole, since its line says why the
    same brief is there again. So is a follow-up's, which has no brief.
    """
    line, _, brief = text.partition("\n")
    return brief if brief and line.startswith(_FIRST_WORDS) else text


def run_is_open(events: Sequence[Event]) -> bool:
    """Say whether an occurrence's session has a run that has not ended, or will have.

    A session that has not started its run yet counts as open, so a kill
    between the claim and the run, or between the wake test and the run,
    does not let the next occurrence of the job start beside it. So does
    one whose last attempt's end said a repair follows, so the gap
    before the repair's run lets no next occurrence in. One whose wake test
    found nothing new will start no run of the job's, so it is not. A run that
    waits for your yes to what the job put aside keeps no next occurrence out.
    """
    if _found_nothing_new(events):
        return False
    if not any(event.type == RUN_STARTED for event in events):
        return True
    chain = _chain(events)
    follow_ups = {
        event.run_id
        for event in events
        if event.type == RUN_STARTED and event.payload.get("trigger") == FOLLOW_UP
    }
    return open_run_id(events) not in (None, *follow_ups) or (
        bool(chain) and _repair_after(chain[-1]) is not None
    )


def settle(
    row: OccurrenceRow, events: Sequence[Event], outbox_rows: Sequence[OutboxRow]
) -> Settled | Repair | None:
    """Give the state an unsettled occurrence moves to now, a repair, or None.

    `events` is its session's whole log and `outbox_rows` that session's
    rows of the outbox. A wake test that found nothing new used the job's
    message up, so the occurrence is skipped, whatever run of yours came
    after it in the session. Otherwise the run read is the chain's last
    attempt: the job's own run, then its repairs. Runs of yours in the
    session are no attempt, and change nothing. An attempt whose end said
    a repair follows gives `Repair`, and the row stays as it is. A coding
    job whose run never started, as its copy could not be made, is refused
    once the session's workspace notice is in the outbox. A run, first or
    repair, that could not start as no config was in use is refused once
    its notice is in the outbox. None is for no change.
    """
    if _found_nothing_new(events):
        return Settled("skipped", NOTHING_NEW)
    chain = _chain(events)
    if not chain:
        return _before_its_run(row, outbox_rows)
    run = chain[-1]
    ended = run[-1] if run[-1].type == RUN_END else None
    if ended is None:
        return _while_open(row, events)
    repair = _repair_after(run)
    if repair is not None:
        # A repair that could not start never will: its brief is used up.
        refused = _no_config_told(row, repair_key(row, repair.attempt), outbox_rows)
        return repair if refused is None else refused
    if any(_closed_unanswered(event) for event in run):
        return Settled("expired", None)
    return _after_end(row, run, ended, outbox_rows)


def _before_its_run(
    row: OccurrenceRow, outbox_rows: Sequence[OutboxRow]
) -> Settled | None:
    # A coding job whose copy could not be made is told so once, by the
    # session's workspace notice, and its run never starts: the
    # occurrence is refused, and the next one starts as usual.
    notice = workspace_notice_out_id(row.session_id or "")
    if any(out.out_id == notice for out in outbox_rows):
        return Settled("refused", "workspace")
    return _no_config_told(row, row.key, outbox_rows)


def _no_config_told(
    row: OccurrenceRow, key: str, outbox_rows: Sequence[OutboxRow]
) -> Settled | None:
    # The worker told that the run of the brief `key` could not start, as
    # no config was in use, and used that brief up.
    notice = job_notice_out_id(row.session_id or "", key, NO_CONFIG_REASON)
    if any(out.out_id == notice for out in outbox_rows):
        return Settled("refused", NO_CONFIG_REASON)
    return None


def _found_nothing_new(events: Sequence[Event]) -> bool:
    # A job's session holds one wake check at most: the one of its message.
    return any(
        event.type == WAKE_CHECKED and event.payload.get("result") == "nothing_new"
        for event in events
    )


def _closed_unanswered(event: Event) -> bool:
    # A question nobody answered in time, or a held call whose time to
    # catch up ended: either way the run went on without it.
    if event.type == APPROVAL_EXPIRED:
        return True
    return event.type == TOOL_RESULT and event.payload.get("harness") == "lapsed"


def _while_open(row: OccurrenceRow, events: Sequence[Event]) -> Settled | None:
    view = view_of(events)
    if isinstance(view, Failure):
        # The worker fails on the same events: the row waits for a fix.
        return None
    # A call held while all work is kept on this Mac waits as a question
    # does: for you.
    held = any(call.held_at is not None for call in view.open_calls)
    now = Settled("waiting" if view.open_requests or held else "running", None)
    # So does a run that needs you to sign in again.
    need = view.sign_in_need
    if need is not None and need.awaited:
        now = Settled("waiting", sign_in_wait_reason(need.awaited[0]))
    return None if now == Settled(row.state, row.reason) else now


def _after_end(
    row: OccurrenceRow,
    run: Sequence[Event],
    ended: Event,
    outbox_rows: Sequence[OutboxRow],
) -> Settled | None:
    reason = _text(ended, "reason")
    detail = _text(ended, "detail")
    if (reason, detail) == ("limit", "daily_cap"):
        return Settled("refused", "daily_cap")
    job = job_of(row)
    # A repair was started because the local model did answer the first.
    first = attempt_of(run[0]) == 0
    if job.kept_here and first and (reason, detail) == ("failed", "no_model"):
        return Settled("refused", "local_model_down")
    if reason != "done":
        return Settled("failed", f"{reason}:{detail}" if detail else reason)
    ours = _of_run(row, run, outbox_rows)
    given_up = [out for out in ours if out.state == "given_up"]
    if given_up:
        return Settled("delivery_failed", given_up[0].reason)
    if not all(out.state == "sent" or _stays_on_the_mac(row, out) for out in ours):
        # Delivery is still going on.
        return None
    if job.watch is not None:
        # Nobody reads a look's reply, so only what it said it found counts.
        why = why_failed(look_said(run))
        return Settled("ok", None) if why is None else Settled("failed", why)
    verdict = _verdict_of(run)
    if verdict is not None and verdict.payload.get("outcome") == "fail":
        # The last attempt's reply reached you, and its check failed.
        return Settled("failed", f"check:{_text(verdict, 'check_id')}")
    return Settled("ok", None)


def _stays_on_the_mac(row: OccurrenceRow, out: OutboxRow) -> bool:
    # A message kept on the Mac is delivered once it is saved: the app
    # shows it in the job's chat whenever you look, and its receipt only
    # says you looked. Waiting for that would hold the occurrence open, and
    # skip every later time of the job as an overlap, until you did. The
    # job's own place is the one its row was claimed with.
    if out.place is not None:
        return out.place == "mac"
    return row.deliver_to == "terminal"


def _chain(events: Sequence[Event]) -> list[Sequence[Event]]:
    # The job's own run, then its repairs, in the order of their attempts,
    # each from its `run_started` to its `run_end`, or to the log's end
    # while it is open. A run of yours in the session is in no chain.
    runs: list[Sequence[Event]] = []
    start: int | None = None
    for place, event in enumerate(events):
        if event.type == RUN_STARTED:
            start = place
        elif event.type == RUN_END and start is not None:
            runs.append(events[start : place + 1])
            start = None
    if start is not None:
        runs.append(events[start:])
    chain = [run for run in runs if _text(run[0], "trigger") in ("job", "repair")]
    chain.sort(key=lambda run: attempt_of(run[0]))
    attempts = [attempt_of(run[0]) for run in chain]
    if len(set(attempts)) != len(attempts):
        # The inbox keeps one row for each repair's attempt.
        raise ValueError("two runs of a job's occurrence have the same attempt")
    return chain


def _repair_after(run: Sequence[Event]) -> Repair | None:
    # The run's end decided it, as its `reply_ready` saved: that one choice
    # weighed the verdict, the repairs left and a stop, so nothing here
    # weighs them again.
    if run[-1].type != RUN_END:
        return None
    ready = next((event for event in run if event.type == REPLY_READY), None)
    if ready is None or ready.payload.get("repair") is not True:
        return None
    verdict = _verdict_of(run)
    if verdict is None:
        raise ValueError("a run a repair follows holds no verdict")
    return Repair(attempt_of(run[0]) + 1, verdict.seq)


def _verdict_of(run: Sequence[Event]) -> Event | None:
    return next((event for event in run if event.type == CHECK_VERDICT), None)


def _of_run(
    row: OccurrenceRow, run: Sequence[Event], outbox_rows: Sequence[OutboxRow]
) -> list[OutboxRow]:
    # The rows whose out id is worked out from an event of the run, oldest
    # first, as the outbox gives them.
    session_id = row.session_id or ""
    ids = {out_id_for(session_id, event.seq) for event in run}
    ids |= {closed_out_id(session_id, event.seq) for event in run}
    return [out for out in outbox_rows if out.out_id in ids]


def _local(at: str, job: ScheduledJob) -> datetime:
    return datetime.fromisoformat(at).astimezone(ZoneInfo(job.zone))


def _text(event: Event, name: str) -> str:
    value = event.payload.get(name)
    return value if isinstance(value, str) else ""


def _mode_words(mode: OccurrenceMode) -> str:
    # A match, so that pyright refuses a new mode that has no words here.
    match mode:
        case "on_time":
            return "on time"
        case "catch_up":
            return "as a catch-up"
        case "by_hand":
            return "because you started it"
