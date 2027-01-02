"""The port the core calls to list the tools, run reads, and plan and apply changes."""

import hashlib
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import ClassVar, Literal, Protocol

from lamplighter.ports.connector_server import SendRule
from lamplighter.ports.effect_ledger import ActionClass
from lamplighter.ports.failure import Failure
from lamplighter.ports.json_text import canonical_json
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.model import ImagePart, ToolSpec
from lamplighter.ports.use_card import UseCard
from lamplighter.ports.verdict import CheckOutcome

type ToolEffect = Literal["none", "done"]
# What a change on one of Lamplighter's own pages takes there: nothing more than
# asking, a press, or your touch.
type PageYes = Literal["none", "press", "strong"]


@dataclass(frozen=True, slots=True)
class ToolEntry:
    """The harness's record of one tool: what the model is told, and more.

    `spec` is all the model is told. `action_class` says whether a call
    reads or changes something. `output_cap` is the most characters of the
    tool's text that reach the model. The class and the flags come from
    this repo's own code, never from the tool's word.

    `taints` says a result shows text you did not type, such as a page, a
    file or a command's output, so a session that gets one is tainted.
    `outward` says a call sends something off this machine, such as the
    address of a fetch. `outside` says the text comes from off this
    machine, so it is wrapped as outside text before the model reads it.
    `seen_by_others` says someone other than you can see what a call sends,
    as a page's owner sees a fetch's address. A call can be outward and
    seen by no one else: a search sent to a service that already holds
    what it searches. `standing` says a call sets up something that
    outlasts the session, such as a job that runs on its own later or a
    skill for later runs, so it always asks and no table can allow it. Its
    call carries the session's marks, `kept_here` and `outside`, as
    arguments the policy checks. `saves_first` says that in a coding
    session the copy is saved before the call, so the call works on the
    copy as it is then. `checked_first` says a change is planned before
    it is asked about, as a standing call is: the tool checks it against
    the world as it is, refuses it at once if it does not fit, and a
    question is put only for a call that does. A press on a page is
    checked so, so its question names the part the page holds.
    `beside_others` says a read may run at the same time as other such
    reads, its own tool's included: each call is whole by itself, and most
    of its time is spent waiting for a service to answer.
    `in_work_folder` says a change writes in the run's work folder, so it
    never runs beside another such change. `only_tells` says that what a
    standing call sets up only reads and tells you, and changes and sends
    nothing. A press is then enough for its yes, after outside text too, and
    its plan may say that no yes is needed. `sends` says how a job may send
    with the tool by itself, to a place you agreed to, or is None. `own_pages`
    says it is about Lamplighter's own pages, such as its settings. Such a
    change takes the yes its page takes, which its plan gives, and only a chat
    with you may make it. Its call carries the session's id, as `from_chat`.
    `only_with_you` says that only a chat with you has the tool, since a job's run
    has nobody there to answer.
    `meanings` says what is so after such a change, for the reading of your words
    that comes before some changes. Its keys are a change's `do`, `what` and `to`
    with a space between, or only the first of them, or `do` and `to`. A text may
    hold `{what}` and `{to}`.
    `sheet_into` says that a call names a sheet, whose Excel file code makes and
    puts in the argument of this name, or is None.
    """

    spec: ToolSpec
    action_class: ActionClass
    output_cap: int
    taints: bool
    outward: bool
    outside: bool
    seen_by_others: bool
    standing: bool = False
    saves_first: bool = False
    checked_first: bool = False
    beside_others: bool = False
    in_work_folder: bool = False
    only_tells: bool = False
    sends: SendRule | None = None
    sheet_into: str | None = None
    own_pages: bool = False
    only_with_you: bool = False
    meanings: Mapping[str, str] = MappingProxyType({})


@dataclass(frozen=True, slots=True)
class Plan:
    """What a tool says before a change: its target, a probe, an undo recipe.

    `target` is one short text that depends only on the tool and the
    arguments. `probe` is the recipe for checking later whether the change
    happened, and `undo` the recipe for putting things back. Either is None
    when nothing can do that job. Both are plain data the ledger saves.
    `whole` is what the change would make, as its question shows it whole,
    such as the job a call would save as the file would hold it. It is
    saved with the question, and None for a tool that shows only its
    arguments. After your yes the plan is made again, and nothing runs
    unless its `whole` is the same, so it holds no time of the plan.
    `said` is a sentence of the tool's own that the question shows under the
    arguments, for what they alone would not tell you.
    `press_is_enough` says the change is one you make with a single press on
    its own page, such as pausing a job, so its question may be answered with
    a press too, though the tool's other changes ask for the stronger yes.
    `needs_no_yes` says that this change can only make a check tell you more. It
    counts for a tool whose entry says `only_tells`, and for no other.
    `page_yes` is what a change on one of Lamplighter's own pages takes there,
    and `asks_after_outside` says that it takes at least a press in a chat that
    has read text from outside.
    """

    target: str
    probe: JsonObject | None
    undo: JsonObject | None
    whole: JsonObject | None = None
    press_is_enough: bool = False
    said: str | None = None
    needs_no_yes: bool = False
    page_yes: PageYes = "none"
    asks_after_outside: bool = False


@dataclass(frozen=True, slots=True)
class TestsOnTree:
    """What a run of the tests check said of the snapshot whose tree is `tree`.

    Only what a reply's footer names, so a saved one stays small.
    `rules_hash` is the hash of the test rules it ran under, so a result
    under rules changed since is not named. `started` is False when the
    change broke a rule, so the test command never started; tests that
    started may still have not run, as the outcome then says. `missed`
    names, as "path 41-44", the first few changed files with function lines
    no test ran, and `missed_files` counts all of them. `missed` is None
    when no line was seen, as when the recorder was off.
    """

    # A class whose name starts with Test is not a test, and says so.
    __test__: ClassVar[bool] = False

    tree: str
    rules_hash: str
    outcome: CheckOutcome
    started: bool
    missed: tuple[str, ...] | None
    missed_files: int


# What the harness puts in a command's or a search's call: the files and folders
# kept on this Mac that it may not reach, whole. No schema offers it to a model.
CLOSED_PATHS = "closed_paths"
# What it puts in a command's call that no yes of yours is for: that it may change
# only what an undo can put back. Its plan has no undo when no copy of the folder
# fits. No schema has it either.
UNDO_ONLY = "undo_only"

type LeftOutKind = Literal["chat", "fact", "job", "artifact", "file"]


@dataclass(frozen=True, slots=True)
class LeftOut:
    """A thing a call would have given, but for being kept on this Mac.

    `title` is what you call it: the name of a chat, a job or an artifact, a
    fact's words, or a file's path. A file has its whole path as its id.
    """

    kind: LeftOutKind
    id: str
    title: str


@dataclass(frozen=True, slots=True)
class PageLink:
    """A row or a button under a step that opens one of Lamplighter's own pages.

    `page` is the page, and `id` the one thing on it to open, if it is about
    one. `title` names it, and `note` says one thing more, such as what a waiting
    question asks. `act` is what a press does there in place of only opening it:
    `delete` asks to delete the chat `id` as its own page does, and `say` sends the
    title as your message in the chat the button is in. `note_outside` says that
    the note may hold words from outside, as it is taken to unless it is known not to.
    """

    page: str
    title: str
    id: str | None = None
    note: str | None = None
    act: Literal["delete", "say"] | None = None
    note_outside: bool = True


@dataclass(frozen=True, slots=True)
class ToolResult:
    """What a tool gave back: a text, whether it says something went wrong, and
    whether the call changed anything.

    `effect` is "none" when the call changed nothing, and "done" when it
    changed something or may have. `undo` is the undo recipe when it is
    known only after the call, as a command's is, and None keeps the plan's.
    `tests` is what a tool that ran the tests check found, which the
    harness keeps beside the result for the reply's footer. `images` are
    the images it found, already prepared and kept. The model reads only
    the text and the images. `clean` is for a tool whose entry says that
    its results hold text from outside: it says that this one does not, so
    it is not marked or wrapped as such. `others_skill` names a skill someone else
    wrote whose instructions it holds. `left_out` are the things kept
    on this Mac that the call passed over. You are shown them, and the model
    is never told of them. `pages` are rows and buttons you see under the step.
    `refused` says of an error with
    `effect` "none" whether the call was turned down as it was written, so
    writing it again the same way is no use. None leaves that to the kind of
    tool: a change that gave such an error was turned down, and a read was
    not, since its errors are mostly about what it looked for. A read that
    checks what it is given says True, and a change that met trouble, such
    as a browser that stopped, says False. `use` is what a count of
    your own use found, which the app draws beside the answer.
    """

    text: str
    is_error: bool
    effect: ToolEffect
    undo: JsonObject | None = None
    tests: TestsOnTree | None = None
    images: tuple[ImagePart, ...] = ()
    clean: bool = False
    others_skill: str | None = None
    left_out: tuple[LeftOut, ...] = ()
    pages: tuple[PageLink, ...] = ()
    refused: bool | None = None
    use: UseCard | None = None


@dataclass(frozen=True, slots=True)
class ServerQuestion:
    """A question a tool's server asked you before it would run a call.

    `server` is the server's name in your own files, never a name the
    server gives itself, since the model is told it. `text` is all the
    server asked, in its own words. `yes` is what your yes sends it, from
    your own file, and `label` is what the server itself calls that
    answer. Nothing ran.
    """

    server: str
    text: str
    yes: str
    label: str


def question_hash(question: ServerQuestion) -> str:
    """Give the hash a yes to this question is bound to: all four of its fields."""
    text = canonical_json(
        [
            "server_question",
            question.server,
            question.text,
            question.yes,
            question.label,
        ]
    )
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class ToolProvider(Protocol):
    """The tools the model may call.

    Callers can rely on this:

    - `list_tools` gives the same entries, sorted by name, every time it is
      called in one process. Every schema is an object schema that uses only
      the keywords the core's schema check knows.
    - `call` is for a tool whose class is "read". It leaves the world as it
      found it, so it may run twice. Its result has `effect` "none".
    - `plan` and `apply` are for a tool of any other class. `plan` changes
      nothing in the world, though it may save a blob. It gives a Plan, or a
      ToolResult with `effect` "none" when nothing will be changed: a
      refusal, with `is_error` set, or a change already in place, without.
    - `target` reads nothing and changes nothing: the same name and
      arguments always give the same text. For a change, the target of
      `plan` is the target `target` gives for the same name and arguments.
    - `apply` carries out exactly the plan it is given. If the world no
      longer matches the plan, it changes nothing and says so in a result
      with `effect` "none". It says truly what it did: `effect` is "none"
      only when the plan's target is as it was. A Failure from `apply` sets
      its own `effect` the same way, or "unknown" when the tool cannot say.
    - `apply` is called at most once for one effect, and never repeats
      itself.
    - A tool cancelled while it changes something answers with its true
      result when it can. One that cannot say what happened gives no value.
    - `check` only reads. It gives True when the probe shows the change in
      place, False when it shows the change is not, and None when it cannot
      tell. It gives None for a probe of a kind it does not know, for a
      probe made for another place than the one this provider works in, and
      for a probe whose `apply` this provider has started and not ended.
    - No method raises for bad arguments. A mistake the model can fix is a
      ToolResult with `is_error` set. An expected failure is a Failure.
    - A Failure of kind `needs_user` from a connector's tool means one thing:
      the call ran nothing, since only a new sign-in to its server helps.
    - The UTF-8 form of a tool's text is at most 26,214,400 bytes.
    - `call` and `apply` may give a `ServerQuestion`: the tool's server
      asked you to confirm the call first, so nothing happened, and the
      `apply` is that effect's one call. A later call of the same tool and
      arguments that gives back the question's hash as `confirmed` has the
      server's question answered with your yes, but only when the question
      the server asks then has that same hash; otherwise it gives the new
      question. Only a provider whose server can ask reads `confirmed`. A
      provider that wraps another passes it on as it is, and passes a
      question back as it is.
    - A provider never asks anyone anything, never decides whether a call is
      allowed, and never writes to the log or the ledger.
    """

    def list_tools(self) -> tuple[ToolEntry, ...]:
        """Give the entry of every tool, sorted by name."""
        ...

    def target(self, name: str, arguments: JsonObject) -> str:
        """Give the one short text that names what this call touches."""
        ...

    async def call(
        self, name: str, arguments: JsonObject, confirmed: str | None = None
    ) -> ToolResult | ServerQuestion | Failure:
        """Run the read `name` with these arguments, and give what it said."""
        ...

    async def plan(
        self, name: str, arguments: JsonObject
    ) -> Plan | ToolResult | Failure:
        """Say what a change would touch, how to check it, and how to undo it."""
        ...

    async def apply(
        self, name: str, arguments: JsonObject, plan: Plan, confirmed: str | None = None
    ) -> ToolResult | ServerQuestion | Failure:
        """Carry out exactly this plan, or change nothing and say why."""
        ...

    async def check(self, probe: JsonObject) -> bool | None:
        """Say whether the change a probe describes is in place, or None."""
        ...
