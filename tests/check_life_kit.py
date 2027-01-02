"""A made-up check from new email to its chat: the tick, its looks and the teller.

The parts are the service's own, on one store on the drive. The watch of the email
and the model say what the test gives them.
"""

import dataclasses
from collections.abc import Mapping, Set
from datetime import timedelta
from pathlib import Path

from lamplighter.adapters import ScriptedReply, ScriptedTool, ScriptedTools
from lamplighter.adapters.in_memory import InMemoryBlobStore
from lamplighter.adapters.sqlite import SqliteInbox, SqliteJobLedger
from lamplighter.app.chat import Connectors
from lamplighter.app.job_ticker import JobParts, JobTicker, job_spec
from lamplighter.core import (
    GrantedSet,
    MailLook,
    MailPlace,
    RunLimits,
    RunSpec,
    run_turn,
)
from lamplighter.core.look_ending import END_LOOK
from lamplighter.core.policy import Rule
from lamplighter.ports import (
    CameBefore,
    Event,
    Failure,
    HealthCheck,
    JsonObject,
    JsonValue,
    ModelProfile,
    NewMail,
    OccurrenceRow,
    ServerQuestion,
    ToolCallPart,
    ToolEntry,
    ToolResult,
    ToolSpec,
    Watch,
    WorkspaceInfo,
    question_hash,
)
from tests.asking_tools import QUESTION
from tests.check_chat_kit import MOST, CheckChat, run, says
from tests.model_samples import PROFILE
from tests.owner_link.no_search import NoArtifacts
from tests.service_kit import service_config
from tests.tooling_kit import tooling_for
from tests.watch_kit import EMAIL

READ, SEND, FETCH = "gmail__search", "gmail__send", "web_fetch"
PLACE: MailPlace = ("the-lease", "gmail")
MAIL = GrantedSet("gmail", "Made-up mail.", (READ, SEND))
READ_ON = "read_output"
_ANY: JsonObject = {"type": "object", "properties": {}}
DONE = says("Done.")


class _MailAndWeb(ScriptedTools):
    """Scripted tools whose fetch names the page it opens, as the real one does.

    With `server_asks`, the mail's server asks for a yes before each read, and with
    `others_see`, others see that a read was made.
    """

    server_asks = False
    others_see = False

    def list_tools(self) -> tuple[ToolEntry, ...]:
        """Give the tools, each marked with who sees its reads."""
        entries = super().list_tools()
        if not self.others_see:
            return entries
        return tuple(dataclasses.replace(one, seen_by_others=True) for one in entries)

    # A port's `call` may give a question, which the plain scripted tools never do.
    async def call(  # pyright: ignore[reportIncompatibleMethodOverride]
        self, name: str, arguments: JsonObject, confirmed: str | None = None
    ) -> ToolResult | ServerQuestion | Failure:
        """Read, or give the server's question while no yes to it comes along."""
        if self.server_asks and name == READ and confirmed != question_hash(QUESTION):
            return QUESTION
        return await super().call(name, arguments, confirmed)

    def target(self, name: str, arguments: JsonObject) -> str:
        """Give the address of a page, and `.` for anything else."""
        del name
        return str(arguments.get("url", "."))


def looks(*calls: tuple[str, JsonObject]) -> ScriptedReply:
    parts = tuple(ToolCallPart(f"c{n}", *call) for n, call in enumerate(calls))
    return ScriptedReply(parts, "tool_calls")


def ends_look(
    *findings: JsonObject, ending: str | None = None, **more: JsonValue
) -> ScriptedReply:
    said: JsonObject = {
        "ending": ending or ("done" if findings else "nothing_new"),
        "headline": "Rosa wrote",
        "findings": list[JsonValue](findings),
        **more,
    }
    return looks((END_LOOK, said))


def found(headline: str = "Rosa sent the lease", **more: JsonValue) -> JsonObject:
    words = "It is attached."
    quiet = {"user_must": "", "otherwise": ""}
    return {"topic": 1, "headline": headline, "words": words, **quiet, **more}


class CheckLife(CheckChat):
    """The chat and its check, with the tick that starts and settles its looks."""

    def __init__(self, folder: Path, watch: Watch = EMAIL) -> None:
        super().__init__(folder, watch)
        self.called: list[str] = []
        # What each page that is opened says.
        self.page = "URL: made up\n\nNo free times."
        self.skills: frozenset[str] | None = frozenset()
        self.mail: dict[MailPlace, MailLook] = {}
        self.rehearsed = 0
        # Whether your main model is on this Mac.
        self.here = False
        # Whether your rules ask before the account is read.
        self.reads_ask = False
        # Whether a look counts as started by the mail that started it.
        self.started_by_mail = True
        self.ledger = SqliteJobLedger(self.connection)
        inbox = SqliteInbox(self.connection, MOST)
        self.mail_and_web = self._tools()
        self.loop = dataclasses.replace(
            self.loop, inbox=inbox, tools=self.mail_and_web, jobs=self.ledger
        )
        self.config = service_config(folder)
        self.connectors = Connectors(sets=(MAIL,))
        self.tooling = dataclasses.replace(
            tooling_for(self.config, self.loop.tools)(InMemoryBlobStore(MOST)),
            connectors=self.connectors,
        )
        self.ticker = JobTicker(
            JobParts(
                folder=folder,
                saved=self.jobs,
                ledger=self.ledger,
                findings=self.findings,
                artifacts=NoArtifacts(),
                inbox=inbox,
                outbox=self.outbox,
                log=self.log,
                clock=self.clock,
                repos=(),
                local_models=self._local_models,
                skills=self._skills,
                profiles=self._profiles,
                phone_paired=lambda: True,
                wake=lambda: None,
                rehearse=self._rehearse,
                connectors=lambda: self.connectors,
                workspaces=self._copies,
                starts_here=self._starts_here,
                mail=self._mail,
            )
        )
        self.tick()

    def _tools(self) -> _MailAndWeb:
        def tool(name: str, outward: bool = False) -> ScriptedTool:
            async def answer(arguments: JsonObject) -> ToolResult:
                del arguments
                self.called.append(name)
                said = self.page if name == FETCH else "Rosa: the lease is attached."
                return ToolResult(said, False, "none")

            spec = ToolSpec(name, "A made-up tool.", _ANY)
            return ScriptedTool(spec, answer, taints=True, outward=outward)

        return _MailAndWeb(
            [tool(READ), tool(SEND, outward=True), tool(FETCH), tool(READ_ON)]
        )

    async def _starts_here(self, model: str | None) -> bool | Failure:
        del model
        return self.here

    async def _local_models(
        self, own_model: str | None
    ) -> Mapping[str, HealthCheck] | None | Failure:
        del own_model
        return {"local": self} if self.here else None

    async def health(self) -> Failure | None:
        """Say that the made-up model on this Mac is up."""
        return None

    async def _skills(self, kept_here: bool) -> frozenset[str] | None | Failure:
        del kept_here
        return self.skills

    async def _profiles(self) -> Mapping[str, ModelProfile] | None | Failure:
        return {"frontier": PROFILE}

    async def _copies(self) -> tuple[WorkspaceInfo, ...] | Failure:
        return ()

    async def _rehearse(
        self, row: OccurrenceRow, before: CameBefore | None
    ) -> Failure | None:
        del row, before
        self.rehearsed += 1
        return None

    async def _mail(
        self, could_start: Set[str]
    ) -> Mapping[MailPlace, MailLook] | Failure:
        del could_start
        return self.mail

    def later(self, **time: float) -> None:
        self.clock.wall_step += timedelta(**time)

    def tick(self) -> None:
        """One tick of the service's: the jobs first, and then what was found."""
        failed = run(self.ticker.tick())
        assert failed is None, failed
        super().tick()

    def mail_came(self, *ids: str) -> None:
        marks = run(self.ledger.mail_marks())
        assert not isinstance(marks, Failure)
        senders = tuple(sorted(one.at for one in _watch(self).looks_at))
        upto = dataclasses.replace(marks[PLACE], place=ids[-1])
        self.mail[PLACE] = MailLook(marks[PLACE], senders, NewMail(ids, 0, upto))
        self.tick()

    @property
    def rows(self) -> tuple[OccurrenceRow, ...]:
        """The check's looks, newest first."""
        rows = run(self.ledger.rows("2000-01-01T00:00:00.000Z", 100))
        assert not isinstance(rows, Failure)
        return rows

    def spec(self, row: OccurrenceRow) -> RunSpec:
        limits = RunLimits(None, None, None, None)
        spec = job_spec(
            self.config, row, self.tooling, self.tooling, "rev", False, limits
        )
        # The loop's one made-up model stands for the one the settings name.
        own = self.chat_spec
        by_mail = spec.started_by_mail and self.started_by_mail
        spec = dataclasses.replace(
            spec, models=own.models, routes=own.routes, started_by_mail=by_mail
        )
        if not self.reads_ask:
            return spec
        asks = Rule("ask_first", "ask", tool=READ)
        return dataclasses.replace(spec, rules=(asks, *spec.rules))

    def look(self, *replies: ScriptedReply) -> OccurrenceRow:
        """Carry the look that was started to its end, and let the next tick see it."""
        row = self.rows[0]
        assert row.state == "running", row
        self.script = list(replies)
        deps = dataclasses.replace(
            self.loop.deps, jobs=self.ledger, saved_jobs=self.jobs
        )
        turned = run(run_turn(row.session_id or "", self.spec(row), deps))
        assert not isinstance(turned, Failure), turned
        assert self.script == [], "the model was asked fewer times than the test says"
        self.later(seconds=15)
        self.tick()
        return self.rows[0]

    def of_look(self, row: OccurrenceRow) -> tuple[Event, ...]:
        events = run(self.log.read(row.session_id or "", 0))
        assert not isinstance(events, Failure)
        return events

    def brief(self) -> str:
        """All that the newest look was told, as its model read it first."""
        assert self.asked[-1].messages[0].role == "user"
        first = self.asked[-1].messages[0]
        return "\n".join(part.text for part in first.parts if part.kind == "text")


def _watch(life: CheckChat) -> Watch:
    assert life.check.watch is not None
    return life.check.watch
