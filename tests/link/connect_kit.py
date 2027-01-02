"""A link with a chat, a job and an app to connect, for the tests of an ask for one."""

import asyncio
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import timedelta
from pathlib import Path
from typing import Any

from lamplighter.adapters import ScriptedReply
from lamplighter.adapters.in_memory import InMemoryRolloutLedger
from lamplighter.adapters.sqlite import (
    SqliteChangeStore,
    SqliteJobLedger,
    SqliteJobStore,
)
from lamplighter.app.connector_file import mapping_path
from lamplighter.app.link import ACTS, Feed, JobsParts, LinkContext, OwnParts
from lamplighter.app.link.app_asks import apps_jobs_need
from lamplighter.app.link.attention_sessions import AttentionSessions
from lamplighter.app.link.connectors import connector_get
from lamplighter.app.link.run_attention import runs_to_look_at
from lamplighter.core import GrantedSet, asking_run_spec, job_run_spec, run_turn
from lamplighter.core.accounts import Account
from lamplighter.core.connect_app import CONNECT_APP
from lamplighter.core.link import Outside, Timeline, new_fold, timeline_of
from lamplighter.ports import (
    USER_MESSAGE,
    Event,
    Failure,
    Inbound,
    OccurrenceRow,
    ScheduledJob,
    TextPart,
    ToolCallPart,
    inbound_event_id,
    utc_text,
)
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import AccountUse
from scripts.made_up_jobs import set_jobs
from tests.fake_clock import START
from tests.link.act_kit import asked, present
from tests.link.chat_kit import CLIENT, ChatBench, chat_bench, run
from tests.link.test_connectors import ENDS, Bench, made_bench
from tests.link.version_kit import version_stores
from tests.loop_kit import in_memory, in_order
from tests.model_by_request import ModelByRequest
from tests.run_history import SESSION, SPEC
from tests.saved_jobs_kit import job_saved
from tests.schedule_kit import NO_REPOS, job
from tests.test_connector_file import HTTP_FILE
from tests.test_connector_review import TOKEN
from tests.test_job_check_step import job_brief
from tests.test_job_ending import ends
from tests.watch_kit import NoFindings

WHY = "To read what the team said."
DIGEST = job("digest")
JOB_SESSION = "j" * 64
# The made-up notes server's file, as an account of Slack.
SLACK = HTTP_FILE.replace('name = "notes"', 'name = "slack"', 1)
TOOLS = ("slack__list_notes", "slack__add_note")


def ask(app: str = "slack", why: str = WHY) -> ScriptedReply:
    """Give a reply that asks for an app after a few words."""
    call = ToolCallPart("a1", CONNECT_APP, {"app": app, "why": why})
    return ScriptedReply((TextPart("Here's the rest."), call), "tool_calls")


def says(text: str) -> ScriptedReply:
    """Give a reply of words alone."""
    return ScriptedReply((TextPart(text),), "end")


def chat_events(
    replies: Sequence[ScriptedReply], *messages: Inbound
) -> tuple[Event, ...]:
    """Give the events of a chat that is sent the messages, one after another."""

    async def scenario() -> tuple[Event, ...]:
        loop = in_memory(ModelByRequest(in_order(*replies)))
        for message in messages:
            assert not isinstance(await loop.inbox.accept(message), Failure)
            await run_turn(SESSION, asking_run_spec(SPEC), loop.deps)
        return await loop.events(SESSION)

    return asyncio.run(scenario())


def job_events(*replies: ScriptedReply) -> tuple[Event, ...]:
    """Give the events of one run of a job, which says how it went at its end."""

    async def scenario() -> tuple[Event, ...]:
        ended = (ends("done", "Notes read"), says("All but one."))
        loop = in_memory(ModelByRequest(in_order(*replies, *ended)))
        assert not isinstance(await loop.inbox.accept(job_brief()), Failure)
        await run_turn(SESSION, job_run_spec(SPEC), loop.deps)
        return await loop.events(SESSION)

    return asyncio.run(scenario())


def timeline(events: Sequence[Event]) -> Timeline:
    """Fold a chat's events as its timeline shows them."""
    return timeline_of(new_fold(SESSION, Outside()), events)


@dataclass
class ConnectBench:
    """The chats' stores, the made-up app, and a runner of every act."""

    chats: ChatBench
    apps: Bench
    requests: int = field(default=0)
    # The lines and the reason of the last act that asked for a strong yes.
    told: list[str] = field(default_factory=list[str])
    why: str | None = None

    @property
    def context(self) -> LinkContext:
        """Give the link's context."""
        return self.chats.context

    def keep(self, session: str, events: Sequence[Event]) -> None:
        """Save a session's events to the log, at the clock's time now.

        Its runs and messages get ids of their own, as every loop counts from one.
        """
        now = utc_text(self.chats.clock.now())
        for event in events:
            own, payload = {}, event.payload
            if event.type == USER_MESSAGE:
                place = f"{session}-{event.seq}"
                own = {"event_id": inbound_event_id("terminal", place)}
                payload = {**payload, "received_at": now}
            run_id = None if event.run_id is None else f"{event.run_id}-{session[0]}"
            self.chats.save(session, event.type, payload, run_id=run_id, **own)

    def later(self) -> None:
        """Move the clock on a minute."""
        self.chats.clock.wall += timedelta(minutes=1)

    def usable(
        self, *tools: str, server: str = "slack", use: AccountUse = "fits"
    ) -> None:
        """Have the runs be given these tools of an account from now on."""
        account = Account(server, "slack", "Slack", "Slack", use=use)
        self.apps.given.append(
            GrantedSet(f"{server}.notes", "Made-up.", tools or TOOLS, account)
        )

    def act(self, call: str, params: Any) -> object:
        """Send an act as the app does, and answer its challenge if it asks one."""
        self.requests += 1
        params = replace(params, request_id=f"req-{self.requests}")
        runner = self.chats.runner(ACTS)
        found = run(runner.run(call, params, CLIENT))
        if not isinstance(found, Refusal) or found.reason != "confirmation_needed":
            return found
        confirm, lines = asked(found, "strong")
        self.told = [line for line, _ in lines]
        assert found.challenge is not None
        self.why = found.challenge.why
        return run(runner.run(call, replace(params, confirm=present(confirm)), CLIENT))

    def approve(
        self, job: str | None = None, **answers: records.AccountAnswer
    ) -> object:
        """Approve the made-up app as you see it, for a job or for the chats alone."""
        shown = run(
            connector_get(self.context, records.ConnectorGetParams(server="slack"))
        )
        assert isinstance(shown, records.ConnectorGetReturns), shown
        said = tuple(
            records.ToolAnswer(tool=f"slack__{tool}", answer=answer)
            for tool, answer in answers.items()
        )
        params = records.ConnectorApproveParams(
            server="slack",
            tools_hash=shown.connector.tools_hash,
            answers=said or None,
            job=job,
            request_id="set as it is sent",
        )
        return self.act("connector.approve", params)

    def needs(self) -> tuple[records.AttentionEntry, ...]:
        """Give what the chats and the jobs need of you now."""
        chats = run(runs_to_look_at(self.context))
        jobs = run(apps_jobs_need(self.context))
        assert not isinstance(chats, Failure) and not isinstance(jobs, Failure)
        return tuple(e for e in (*chats, *jobs) if e.kind == "connect")

    def waiting(self) -> list[Inbound]:
        """Give each message that waits in the inbox."""
        rows = run(self.chats.inbox.pending())
        assert not isinstance(rows, Failure), rows
        return [row.inbound for row in rows]

    def job(self, job_id: str = "digest") -> ScheduledJob:
        """Give the job as it is saved now."""
        return job_saved(self.chats.connection, job_id)

    def runs(self) -> tuple[OccurrenceRow, ...]:
        """Give the job's runs that have not ended."""
        rows = run(SqliteJobLedger(self.chats.connection).unsettled())
        assert not isinstance(rows, Failure), rows
        return rows


def connect_bench(
    tmp_path: Path,
    jobs: Sequence[ScheduledJob] = (DIGEST,),
    sessions: Mapping[str, str] | None = None,
) -> ConnectBench:
    """Give a bench with Slack signed in and not approved, and these jobs.

    `sessions` names the job of each session that is a job's run.
    """
    apps = made_bench(tmp_path / "apps")
    mapping_path(str(apps.review.own), "slack").write_text(SLACK)
    apps.broker.sign_in("slack", [TOKEN], START)
    apps.broker.ends["slack"] = ENDS
    chats = chat_bench(tmp_path)
    run(set_jobs(chats.connection, jobs))
    of_session = {JOB_SESSION: "digest"} if sessions is None else sessions

    async def outside(session_id: str, own: Sequence[Event]) -> Outside:
        del own
        named = of_session.get(session_id)
        if named is None:
            return Outside()
        return Outside(job=records.JobName(job=named, kept_here=False, rehearsal=False))

    own = OwnParts(
        [
            chats.parts,
            apps.parts,
            JobsParts(
                SqliteJobLedger(chats.connection),
                SqliteJobStore(chats.connection),
                tmp_path,
                NO_REPOS,
                InMemoryRolloutLedger(),
                SqliteChangeStore(chats.connection),
                NoFindings(),
            ),
            AttentionSessions(),
            version_stores(tmp_path / "version"),
        ]
    )
    feed = Feed(replace(chats.context.feed.parts, outside=outside), 0)
    context = replace(chats.context, own=own, feed=feed)
    return ConnectBench(replace(chats, context=context), apps)
