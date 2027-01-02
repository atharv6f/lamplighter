"""The settings one run keeps from its start to its end."""

from dataclasses import dataclass
from typing import Literal

from lamplighter.core.connector_grant import GrantedSet
from lamplighter.core.context_settings import ContextSettings
from lamplighter.core.memory_settings import MemorySettings
from lamplighter.core.policy import Rule
from lamplighter.core.prompt_front import SkillEntry
from lamplighter.core.route_table import NamedModel, Route
from lamplighter.core.screen_settings import ScreenSettings
from lamplighter.ports import (
    CLAIMS,
    CLAIMS_CHECK_HASH,
    ArtifactType,
    CheckRef,
    FrozenPath,
    JsonObject,
    TestRules,
    WorkspaceAsk,
    WorkspaceHandle,
)
from lamplighter.ports.owner_records import Thinking

type RunKind = Literal["chat", "trial", "shadow", "comment", "handed"]


@dataclass(frozen=True, slots=True)
class WakePages:
    """The pages whose change wakes a job, in the order you gave.

    `brief` and `skill` are what the job does with them. A job that is asked
    for something else since its last good run wakes with no page changed.
    """

    urls: tuple[str, ...]
    brief: str
    skill: str | None


# The claim check, named as a check that is a file would be: it has no
# file, so its hash is the hash of its rules.
CLAIMS_REF = CheckRef(CLAIMS, CLAIMS_CHECK_HASH)


@dataclass(frozen=True, slots=True)
class RunSettings:
    """The run settings from the settings file.

    The four `max_` values bound a trial of the bench, so two configs are
    compared under the same limits: model calls, seconds of model and tool
    calls, tokens, and millionths of a dollar. A run of yours is held to the
    limits you set in `[service]` instead, so going back to an earlier
    config never changes what you allow. `ladder_share_permille` is the
    share, in thousandths, of the steps and seconds a model on this Mac
    below the top of its ladder may use before the run moves up.
    """

    system: str
    model_max_output: int
    model_deadline_ms: int
    model_retries: int
    cancel_bound_ms: int
    ladder_share_permille: int
    max_steps: int | None = None
    max_seconds: int | None = None
    max_tokens: int | None = None
    max_micro_dollars: int | None = None


@dataclass(frozen=True, slots=True)
class LookRules:
    """What a check's look may give and read.

    `topics` are the things worth telling, in the check's words, which the look
    names by number. `pages` are the addresses it looks at. A look with none reads
    its account alone.
    """

    topics: tuple[str, ...]
    pages: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class RunSpec:
    """Everything that shapes how a run behaves, built once at start.

    `config_id` is one hash over all of it, saved on `run_started`, so a run
    found open under another config after a restart is ended and not
    carried on under new settings. The four `max_` values are the run's
    limits, each None for no limit, and are in no config id: model calls,
    seconds of model and tool calls, tokens, and millionths of a dollar.
    `model_deadline_ms` bounds one model call with
    its retries, and `cancel_bound_ms` is how long a call that is being cut
    short gets to stop. `ladder_share_permille` is the share of the steps
    and seconds left at a choice that a model on this Mac below the top of
    its ladder may use before the run moves up. `wall` is the executor's record of its
    wall, saved on `run_started` too, because the hash cannot be read back.

    `models` are the model entries of the settings, each with its profile
    and its prices, and `routes` the rule table, in the order of the file.
    `kept_here` says the run may use only models whose calls stay on this
    Mac; it is in the full config id, so a run that was not kept here is
    never carried on as one.

    `system_texts` are the system texts of the front, in their order: the
    system prompt, the order of authority, a coding run's text about its
    copy, your standing instructions, the skills index and the facts about
    Lamplighter. `skills` are the entries of that index: a chat that is going
    keeps the index it began with, and is told what is new. `context` is how
    each prompt is built and kept inside its model's limit.

    `portable_config_id` is the id of the stored config's record, which
    names the same behaviour on any machine, without the wall and the
    folders, and `code_revision` names the code that runs:
    a commit, a commit with a mark for uncommitted changes, or `unknown`.
    Both are saved on `run_started`, so a run can be traced to the config
    and the code that made it.

    `rules` is the safety policy's table, in the order of the file, and
    `approval_ms` how long a question to you stays open. `protected` are
    the absolute paths no change may touch, and `work_dir` the folder a
    relative target is joined to. `kind` says whether you answer the
    questions at a chat, or the bench answers them in a trial, or the run
    is a shadow rehearsal of a candidate config, which changes nothing, or
    it works on a comment of yours: its answer goes to the comment, so it
    puts nothing in the outbox, or it makes one call the app handed over, whose
    end the app shows where you pressed.

    In a coding session, `workspace` is the handle of the copy the run
    works in, `asked` the ask it was made from, `frozen` the paths of the
    copy that the file tools may read and not change, and `tests` the
    repository's test rules. Outside one they are None, None, empty and
    None. A child of a coding run works in the
    same copy with the same `frozen` and `tests`, and its `workspace` is
    None, since only the root saves the copy.

    `memory` is the memory settings when memory is on, and None when it is
    off. With it on, a session's first run saves the memory index it gets.

    `tool_descriptions` are your own texts for tools, as pairs of a tool's
    name and its text, each put in place of the code's description in the
    list of tools the model reads.

    `shows_reply` is True for a review's run, whose reply may quote the
    pull request: each hidden character in it is shown. A child's is
    False. `max_record_bytes` is the most one saved record of the store
    may hold, which such a reply, grown as its hidden characters are
    shown, is kept to fit. It is in no config id, as it changes only where
    such a reply is cut.

    `for_job` is True for the runs a job starts, its rehearsal's too, which
    have the tool that says how the job went. A child's is False, and so is
    that of a run your own message starts in the job's session: it is a
    chat's, with `leaves_job_briefs` True, so its turn starts no run of the
    job's. That one is not in the config id, as it says nothing of how a run
    behaves.

    `look` is set for a job's run that is a check's look: it only reads, asks for
    nothing, says what it found with a tool of its own, and its reply is sent
    nowhere. It is None for every other run.

    `artifact_types` are the types of artifact the run can make, read and
    change, each written in its form, and none for a run without those tools.
    A child has none: what it finds goes to the run that asked.

    `asks_you` is True for a run you talk with, which has the tools that ask
    you a question and hand you what only you can finish, and the one that changes
    Lamplighter's own pages. A job's run, a
    helper's and a trial's have no one to answer, so theirs is False.

    `go_without` are the apps you told the job to do without, by their names
    in the code, and empty for any other run. It is in no config id, as it
    changes only the answer to an ask for one of them.

    `own_job_sent_out` is, for a run of a job that you sent out, the job's id
    and when you did. It opens what the job's own runs did up to then to it.

    `sub_runs` are the kinds of sub-run this run may start, each through
    its tool, and a sub-run's report is cut to `sub_run_output_cap`
    characters. `sub_run_kind` is the kind of a child's run, and None for a
    run that is no child. `depth` is 0 for a run that is no child, and one
    more than its parent's for a child.
    `site_names` are the sites a reader may be started with, as the app
    read them; the core reads no browser settings of its own.

    `connector_sets` are the sets of connector tools the run is granted,
    each with its granted tools, by name. A run lists a set's tools only
    once the set is loaded in its session: from the start when it is in
    `preloaded_sets`, or after the set's account is opened. A run with no
    sets lists no connector tool.

    `screen` is the screen's settings when the screen is on, and None when
    it is off. With it on, every tainting result is read by the screen
    before a model sees it.

    `check` judges a job's run: the job's own check, with the hash its
    file had at the claim, or `CLAIMS_REF`. Every other run, a chat's, a
    trial's and your reply in a job's session, is judged by the claim
    check whatever the spec says, so a job's script never judges what you
    asked for yourself.

    `max_repairs` is how many repairs a failed check of a job's run may
    start: `MAX_REPAIRS` for a job's spec, 0 for every other. Only a run a
    job's brief or a repair started is ever repaired.

    `wake` is the wake test of a job's run, run before the run starts: its
    script, with the hash its file had at the claim, or the pages whose
    change wakes it. It is None for a run with none. It is not in the
    config id: it decides whether a run starts, and nothing of how a run
    behaves once it has.

    `hold_lapses_at` is when a job's occurrence may no longer catch up:
    its due time and its hours to catch up. A step held there, while you
    keep all work on this Mac, is given up then. It is None for a run that
    is not a job's, whose held step waits until you let it go. It is not
    in the config id, as it says nothing of how a run behaves.

    `thinking` is how much the run's model thinks. It is not in the config id,
    as each message says it for the run it starts.

    `started_by_mail` says new email started the job's run, which reads a web
    page only when its address was given to it. It is not in the config id, as the
    occurrence fixes it for all its runs.

    `reads_off_mac` lets a rehearsal, a run of the kind `shadow`, read the web
    and your accounts, as one you asked for does. It is not in the config id,
    as a rehearsal is of the config the real runs have.
    """

    config_id: str
    portable_config_id: str
    code_revision: str
    models: tuple[NamedModel, ...]
    routes: tuple[Route, ...]
    kept_here: bool
    system_texts: tuple[str, ...]
    skills: tuple[SkillEntry, ...]
    context: ContextSettings
    max_steps: int | None
    max_seconds: int | None
    max_tokens: int | None
    max_micro_dollars: int | None
    model_max_output: int
    model_deadline_ms: int
    model_retries: int
    cancel_bound_ms: int
    ladder_share_permille: int
    wall: JsonObject
    rules: tuple[Rule, ...]
    approval_ms: int
    protected: tuple[str, ...]
    work_dir: str
    kind: RunKind
    memory: MemorySettings | None
    tool_descriptions: tuple[tuple[str, str], ...]
    max_record_bytes: int
    check: CheckRef
    max_repairs: int
    wake: CheckRef | WakePages | None
    sub_runs: tuple[str, ...] = ()
    sub_run_output_cap: int = 0
    sub_run_kind: str | None = None
    depth: int = 0
    workspace: WorkspaceHandle | None = None
    asked: WorkspaceAsk | None = None
    frozen: tuple[FrozenPath, ...] = ()
    tests: TestRules | None = None
    site_names: tuple[str, ...] = ()
    shows_reply: bool = False
    for_job: bool = False
    leaves_job_briefs: bool = False
    look: LookRules | None = None
    artifact_types: tuple[ArtifactType, ...] = ()
    asks_you: bool = False
    go_without: tuple[str, ...] = ()
    own_job_sent_out: tuple[str, str] | None = None
    connector_sets: tuple[GrantedSet, ...] = ()
    preloaded_sets: tuple[str, ...] = ()
    screen: ScreenSettings | None = None
    hold_lapses_at: str | None = None
    started_by_mail: bool = False
    reads_off_mac: bool = False
    thinking: Thinking = "normal"

    def model(self, name: str) -> NamedModel:
        """Give the model entry of this name. The settings name each one once."""
        return next(entry for entry in self.models if entry.name == name)
