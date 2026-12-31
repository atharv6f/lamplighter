"""The ports one call of the loop uses, handed in together."""

from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from datetime import tzinfo

from lamplighter.core.artifact_parts import ArtifactParts
from lamplighter.core.day_tally import CapsReached, never_reached
from lamplighter.core.folder_turns import FolderTurns
from lamplighter.core.keep_here import never_kept_here
from lamplighter.core.mode_in_force import auto_mode
from lamplighter.core.no_child_tools import NO_CHILD_TOOLS
from lamplighter.core.no_zone import no_zone
from lamplighter.core.none_coming import none_coming
from lamplighter.core.observers import Observers
from lamplighter.core.out_of_use import none_out_of_use
from lamplighter.core.proofs_taken import ProofsNow, no_key
from lamplighter.core.right_of_way import Way
from lamplighter.core.running_sessions import RunningSessions
from lamplighter.core.sign_in_wait import SignInState, never_awaited
from lamplighter.ports import (
    BlobStore,
    ChangesMade,
    Check,
    ChildTools,
    Clock,
    Compensator,
    EffectLedger,
    EventLog,
    Failure,
    FilesKeptHere,
    HealthCheck,
    IdSource,
    Inbox,
    JobLedger,
    JobStore,
    MemoryStore,
    ModelClient,
    NameFinder,
    Outbox,
    PlaceNames,
    Screen,
    TestRunner,
    ToolProvider,
    Undoer,
    Workspace,
)
from lamplighter.ports.owner_records import PermissionMode


@dataclass(frozen=True, slots=True)
class Deps:
    """Everything outside the loop that the loop reads, writes or calls.

    `models` holds a client for each model entry of the settings that can be
    called now, by its name: a hosted one is there only while its key is. A
    run that chose a model whose key was taken out since still finds its
    client, and is refused by the provider. `health` holds the health check
    of each that runs in a separate process on this Mac. `ledger` records
    every change before and after its tool runs. `blobs` holds the whole
    text of a result that was cut, and `memory` the facts kept across
    sessions. `looks_secret` names the rule a text breaks that keeps it out
    of memory, a secret in use or the shape of one, or gives None.
    `observers`, `running` and `looks_secret` are not
    ports. They touch nothing outside the process, and `running` is shared
    by the whole of it. `daily_cap` gives the daily caps reached so far,
    read before every model call. A caller with no daily caps leaves it
    out. `undoer` puts the work folder's paths back for an undo you said
    yes to. A caller that never undoes, such as a trial of the bench,
    leaves it out. `child_tools` builds the tools of a sub-run's child,
    and a caller that offers no sub-run leaves it out. `compensator` makes
    up for a connector's change in such an undo, and a process with no
    connectors leaves it out. `out_of_use` gives the stored configs taken
    out of use, read as often as the daily caps; a caller whose configs
    never go out of use, such as a trial, leaves it out. `workspace` saves
    and marks the copy of a coding session's run, and a caller whose runs
    work in no copy leaves it out. `tests` runs a repository's tests on a
    save of the copy, for the check of a coding job's run, and a caller
    that runs no coding job leaves it out. `check` runs a job's own check. A
    caller that never carries on a job's run, such as a trial, leaves it
    out. `jobs` is the job ledger, which a test of a job's pages reads its
    last good run from, and `saved_jobs` keeps how each job is set up and
    where it stands, which a job's run writes as it ends. Only the service,
    which runs jobs, gives them.
    `screen` scores tainting results for text aimed at an agent. A caller
    whose settings keep the screen off leaves it out, and with the screen
    on and none given, each result is saved as not screened.
    `default_mode` gives your default permission mode as the caller holds it
    now, which a new chat saves as its own and your reply in a job's session
    is held to; a caller with no owner file leaves it out. `keep_here` says
    whether you keep all work on this Mac now, read at each pass: while it
    does, a run is routed as a private one is and each outward step is held.
    A caller with no owner file leaves it out, and nothing is kept here.
    `proofs` gives what a strong yes from the app is taken with now, read at
    each pass; a caller where no key can be anchored leaves it out. `coming`
    gives what a request calls each model being downloaded to this Mac now:
    a run with no other model to call waits for one of them. A caller that
    downloads no models leaves it out. `sign_in_state(server, since)` says
    whether you have signed in to an account since a call of it was refused at
    `since`, read at each pass of a run that waits for it. A caller that
    leaves it out waits for no sign-in: the run goes on without the call.
    `zone` gives the zone of the time the
    model is told with each message; a caller with no owner, such as a trial
    of the bench, leaves it out, and its model is told no time.
    `name_finder` tells the full names in what a search would send. A caller
    that leaves it out looks for none, such as a trial of the bench, whose
    files are made up, or the memory test, whose tools reach no web.
    `changes_made` reads the changes made in your accounts before, for the
    account you last wrote to somebody from. A caller that leaves it out picks
    no account by that.
    `folder_turns` lets one change at a time into the work folder. A caller
    whose runs share their folder with no other run leaves it out, as a run
    in a copy of its own does. `way` says whether the run goes first on the
    models of this Mac or gives way to a chat there. A caller that runs one
    session at a time leaves it out. `artifacts` keeps the artifacts and holds
    the forms they are written in. A caller whose runs make none, such as a
    trial of the bench, leaves it out. `files_here` knows which files a run
    kept on this Mac wrote. A caller that leaves it out lets each run read every
    file, such as a trial of the bench, or a run in a copy of its own, which is
    kept or not as a whole. `place_names` tells what a channel a
    call sends to is called, for its question. A caller with no connectors
    leaves it out.
    """

    log: EventLog
    inbox: Inbox
    outbox: Outbox
    models: Mapping[str, ModelClient]
    health: Mapping[str, HealthCheck]
    tools: ToolProvider
    ledger: EffectLedger
    blobs: BlobStore
    memory: MemoryStore
    clock: Clock
    ids: IdSource
    observers: Observers
    running: RunningSessions
    looks_secret: Callable[[str], str | None]
    daily_cap: Callable[[], Awaitable[CapsReached | Failure]] = never_reached
    undoer: Undoer | None = None
    child_tools: ChildTools = NO_CHILD_TOOLS
    compensator: Compensator | None = None
    out_of_use: Callable[[], Awaitable[frozenset[str] | Failure]] = none_out_of_use
    workspace: Workspace | None = None
    tests: TestRunner | None = None
    changes_made: ChangesMade | None = None
    check: Check | None = None
    jobs: JobLedger | None = None
    saved_jobs: JobStore | None = None
    screen: Screen | None = None
    default_mode: Callable[[], PermissionMode] = auto_mode
    keep_here: Callable[[], bool] = never_kept_here
    proofs: Callable[[], ProofsNow] = no_key
    coming: Callable[[], frozenset[str]] = none_coming
    sign_in_state: Callable[[str, str], Awaitable[SignInState]] = never_awaited
    zone: Callable[[], tzinfo | None] = no_zone
    name_finder: NameFinder | None = None
    folder_turns: FolderTurns | None = None
    files_here: FilesKeptHere | None = None
    way: Way = None
    artifacts: ArtifactParts | None = None
    place_names: PlaceNames | None = None
