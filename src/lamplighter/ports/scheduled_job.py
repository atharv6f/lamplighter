"""A job as it is saved: everything you decided about it, and where it stands."""

from dataclasses import dataclass
from typing import Literal

from lamplighter.ports.job_layout import JobLayout
from lamplighter.ports.job_starts import Start
from lamplighter.ports.owner_records import PermissionMode, Telling
from lamplighter.ports.verdict import CLAIMS
from lamplighter.ports.watch import Watch

type DeliverTo = Literal["telegram", "terminal"]

# How long a job's question waits when you set nothing: three days, so one
# asked on a Friday can still be answered on Monday.
DEFAULT_WAIT_HOURS = 72
DEFAULT_CATCH_UP_HOURS = 12


@dataclass(frozen=True, slots=True)
class ToldLine:
    """One thing you told a job.

    `chat` and `message` are the session and the event number of the message
    it came from, or both None for a line typed in the form.
    """

    text: str
    chat: str | None = None
    message: int | None = None


@dataclass(frozen=True, slots=True)
class Until:
    """When a job is over: the end of a local day, words that say when, or both."""

    date: str | None = None
    words: str | None = None


@dataclass(frozen=True, slots=True)
class SendLine:
    """One place a job may send to by itself, as you agreed to with one touch.

    `tool` is the full name of the one tool, so it holds the account. `to` is the
    place as its service names it, compared to the character, and `name` is what
    that service called it when you agreed. `most` is how many times one run of
    the job may.
    """

    tool: str
    to: str
    name: str
    most: int = 1


@dataclass(frozen=True, slots=True)
class ScheduledJob:
    """The setup of a job, which only a decision of yours changes, but for
    `keeps`.

    `starts` say when it runs, all together. Every time and date in it is
    local to `zone`. A run is given the `told` lines in order. `outside` says
    that some of its words were written after their chat had read outside
    text.

    A job is paused while `paused_at` is set, up to the start of the day
    `paused_until` when that is set too. It has ended when `ended_at` is set,
    or once the day of `until` is over. `core/job_state.py` works out which
    holds now, so nothing is written when a date comes.

    Each of the three limits is None where the job sets none, and then what
    you allow any run holds. `check` is `claims` or the name of a check in the
    checks folder. At most one of `wake_test`, a check's name, and
    `wake_on_change`, the pages whose change wakes it, is set.
    `connector_tools` are the model names of the connector tools its runs may
    call, sorted. `model` is the name of a model in the settings, or None for
    your main one. `code` is the repository a coding job works in, and `base`
    the branch its copy starts from, None for the repository's default one.
    `permission_mode` is the mode each of its sessions starts in. `telling`
    says whether a run that passed with nothing to look at again is still
    pushed to you. `skill` is the name of the skill its runs work by, or None.
    `from_chat` is the session of the chat that set it up, or None. That chat
    may be deleted since. `keeps` is the id of the one page or sheet its runs keep up to
    date, which is the job's own page, or None. A run that makes a page of rows for a
    job with none sets it too. `kept_on` holds the words of `until` that a run said
    hold, when you chose to keep the job going all the same. `watch` makes the job a
    check, which has no page and lives in the chat `from_chat`. Its starts, pages,
    tools and `told` lines are then worked out from it. `sends` are the places it may
    send to with nobody looking first. Any other change waits for your yes.

    `kept_here` says that it is kept on this Mac: a kept chat set it up, or it
    ran or is to run on a model on this Mac. `sent_out_at` is when you last said
    to send what it had read and written to a model elsewhere, or None. Its
    runs may then read its own runs up to that time.

    `without` are the apps its runs asked for that you told it to do without, by
    their names in the code. `layout` is how you laid out the job's page, or None
    while it is as Lamplighter lays it out. No run reads it.
    """

    id: str
    name: str
    zone: str
    starts: tuple[Start, ...]
    told: tuple[ToldLine, ...]
    channel: DeliverTo = "telegram"
    kept_here: bool = False
    outside: bool = False
    catch_up_hours: int = DEFAULT_CATCH_UP_HOURS
    wait_hours: int = DEFAULT_WAIT_HOURS
    max_steps: int | None = None
    max_seconds: int | None = None
    max_micro_dollars: int | None = None
    check: str = CLAIMS
    wake_test: str | None = None
    wake_on_change: tuple[str, ...] | None = None
    connector_tools: tuple[str, ...] = ()
    code: str | None = None
    base: str | None = None
    permission_mode: PermissionMode = "auto"
    telling: Telling = "always"
    skill: str | None = None
    from_chat: str | None = None
    keeps: str | None = None
    model: str | None = None
    until: Until | None = None
    paused_at: str | None = None
    paused_until: str | None = None
    ended_at: str | None = None
    sent_out_at: str | None = None
    without: tuple[str, ...] = ()
    kept_on: str | None = None
    watch: Watch | None = None
    sends: tuple[SendLine, ...] = ()
    layout: JobLayout | None = None


def told_text(job: ScheduledJob) -> str:
    """Give what the job was told as the one text a run gets, a line for each."""
    return "\n".join(line.text for line in job.told)


@dataclass(frozen=True, slots=True)
class NextStep:
    """One thing that comes next in a job, and its local day, or None for none."""

    text: str
    date: str | None = None


@dataclass(frozen=True, slots=True)
class Standing:
    """Where a job stands, as one of its runs wrote it.

    `headline` says it in a line, and `line` adds to it. `due_at` and
    `session_id` are of the run that wrote it, and so are the two marks: the
    run had read outside text, and the run was kept on this Mac. You may send the
    job out later, and what a kept run wrote stays here. A run may keep
    the line, or what comes next, from the run before it: `line_from` and
    `next_from` are then the session that first wrote it, and None when it is
    this run's own. `over` holds the words that end the job, when the run said
    that they hold.
    """

    headline: str
    line: str
    next: tuple[NextStep, ...]
    due_at: str
    session_id: str
    outside: bool
    kept_here: bool
    line_from: str | None = None
    next_from: str | None = None
    over: str | None = None
