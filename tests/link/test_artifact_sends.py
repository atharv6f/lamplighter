"""You press to send an artifact out: you are asked, it goes, and the app is told.

The act, the run of the call and the reads work on one real store. The apps are
made-up tools.
"""

import asyncio
import dataclasses
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any, Literal, cast

import pytest

from lamplighter.adapters import ScriptedReply
from lamplighter.adapters.sqlite import SqliteEffectLedger, SqliteOutbox
from lamplighter.app.kept_things import KeptThings
from lamplighter.app.link import ACTS, ActRunner, OwnParts
from lamplighter.app.link.artifact_files import FileMakers, MakeFile
from lamplighter.app.link.artifact_sends import SendParts, artifact_sends, link_of
from lamplighter.app.link.artifacts import ArtifactParts
from lamplighter.app.link.comments import CommentsLink
from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.handed_calls import HandedCallParts
from lamplighter.app.link.run_record_parts import RunRecordParts
from lamplighter.app.readers import ArtifactReader
from lamplighter.core import run_turn
from lamplighter.core.accounts import Account
from lamplighter.core.connector_grant import GrantedSet
from lamplighter.core.event_types import APPROVAL_ASKED
from lamplighter.core.handed_call import handed_spec
from lamplighter.core.link import LEVELS
from lamplighter.core.reply_places import MAC_CHANNEL
from lamplighter.ports import (
    ArtifactAt,
    ByYou,
    DeliveryReceipt,
    Failure,
    JsonObject,
    Outcome,
    Plan,
    ToolEntry,
    ToolResult,
    ToolSpec,
    handed_file,
    utc_text,
)
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import Refusal
from tests.artifact_kit import ARTIFACT
from tests.link.act_kit import refused
from tests.link.test_deleted import artifact, done, titles
from tests.link.test_manage_sessions import CLIENT, LIMIT, Bench, chats_bench, run
from tests.loop_kit import Loop, in_memory
from tests.model_by_request import ModelByRequest
from tests.run_history import SPEC, inbound
from tests.things_kit import things_with

DRIVE = Account("drive", "drive", "Google Drive", "Personal", "jo@larkspur.example")
WORK = dataclasses.replace(DRIVE, id="drive2", name="Work", main=False)
GMAIL = Account("gmail", "gmail", "Gmail", "Personal", "jo@larkspur.example")
NOTION = Account("notion", "notion", "Notion", "Home", None)
LEE = "lee@halyard.example"
WORD = b"a made-up Word file"
TOOLS = {"drive": "save_copy", "gmail": "send_file", "notion": "create_page"}
UNDO: JsonObject = {"kind": "compensate", "v": 1, "arguments": {"fileId": "f-1"}}


@dataclass
class MadeUpApps:
    """The one tool of each account that a send uses. A ToolProvider."""

    accounts: tuple[Account, ...]
    tools: Mapping[str, str] = field(default_factory=lambda: TOOLS)
    done: list[tuple[str, JsonObject]] = field(
        default_factory=list[tuple[str, JsonObject]]
    )
    answer: ToolResult | Failure = ToolResult(
        "Made.", is_error=False, effect="done", undo=UNDO
    )

    def list_tools(self) -> tuple[ToolEntry, ...]:
        anything: JsonObject = {"type": "object", "properties": {}}
        return tuple(
            ToolEntry(
                ToolSpec(
                    f"{each.id}__{self.tools[each.service]}", "Send it.", anything
                ),
                action_class="compensable",
                output_cap=8_000,
                taints=True,
                outward=True,
                outside=True,
                seen_by_others=False,
            )
            for each in self.accounts
        )

    def _name(self, account: Account) -> str:
        return f"{account.id}__{self.tools[account.service]}"

    def target(self, name: str, arguments: JsonObject) -> str:
        del arguments
        return name

    async def call(
        self, name: str, arguments: JsonObject, confirmed: str | None = None
    ) -> ToolResult | Failure:
        raise AssertionError("nothing is only read here")

    async def plan(self, name: str, arguments: JsonObject) -> Plan | Failure:
        return Plan(self.target(name, arguments), probe=None, undo=None)

    async def apply(
        self, name: str, arguments: JsonObject, plan: Plan, confirmed: str | None = None
    ) -> ToolResult | Failure:
        del plan, confirmed
        self.done.append((name, arguments))
        return self.answer

    async def check(self, probe: JsonObject) -> None:
        del probe


def no_model(_request: object) -> ScriptedReply:
    raise AssertionError("a send asks no model")


async def word(at: ArtifactAt, today: date) -> bytes | Failure:
    del at, today
    return WORD


@dataclass
class Desk:
    """One document beside its chats, and the accounts it can be sent through."""

    bench: Bench
    apps: MadeUpApps
    loop: Loop
    context: LinkContext
    runner: ActRunner
    sets: tuple[GrantedSet, ...]

    def presses(self, place: records.SendPlace = "google_drive", **more: Any) -> object:
        """Press to send the document, as the app does."""
        params = records.ArtifactSendParams(
            artifact=more.pop("artifact", ARTIFACT),
            version=more.pop("version", 1),
            place=place,
            request_id=self.bench.request(),
            **more,
        )
        return run(self.runner.run("artifact.send", params, CLIENT))

    def sent(self, place: records.SendPlace = "google_drive", **more: Any) -> str:
        """Press, let the run ask, and give its session."""
        answer = self.presses(place, **more)
        session = str(cast(JsonObject, answer)["session"])
        self.carries_on(session)
        return session

    def carries_on(self, session: str) -> None:
        spec = handed_spec(dataclasses.replace(SPEC, connector_sets=self.sets), ())
        turned = run(run_turn(session, spec, self.loop.deps))
        assert not isinstance(turned, Failure), turned

    def answers(self, session: str, text: Literal["yes", "no"]) -> None:
        """Press a button on the card."""
        events = run(self.loop.events(session))
        (asked,) = [each for each in events if each.type == APPROVAL_ASKED]
        now = utc_text(self.bench.clock.now())
        press = dataclasses.replace(
            inbound(f"press-{session}", ""),
            channel=MAC_CHANNEL,
            conversation=session,
            kind="approval_answer",
            approval_id=str(asked.payload["approval_id"]),
            answer=text,
            sent_at=now,
            received_at=now,
        )
        assert not isinstance(run(self.loop.inbox.accept(press)), Failure)
        self.carries_on(session)

    def card_is_shown(self) -> None:
        """Mark the card as given to the app, as the service's sender does."""
        for out in run(self.loop.due()):
            receipt = DeliveryReceipt(utc_text(self.bench.clock.now()))
            assert run(self.loop.outbox.mark_sent(out.out_id, receipt)) is None

    def shown(self) -> tuple[records.ArtifactSend, ...]:
        """Read the sends as the app does."""
        params = records.ArtifactSendsParams(artifact=ARTIFACT)
        found = run(artifact_sends(self.context, params))
        assert isinstance(found, records.ArtifactSendsReturns), found
        return found.sends


def desk(folder: Path, *accounts: Account) -> Desk:
    """Give a desk with one document, and these accounts connected."""
    bench = chats_bench(folder)
    artifact(bench)
    return desk_with(bench, word, accounts)


def desk_with(
    bench: Bench,
    make: MakeFile,
    accounts: Sequence[Account],
    more: Iterable[object] = (),
    tools: Mapping[str, str] = TOOLS,
) -> Desk:
    """Give a desk for the artifact that is in the store.

    `more` are other parts, and `tools` the one tool of each app.
    """
    stores = bench.context.own.get(KeptThings).artifacts
    apps = MadeUpApps(tuple(accounts), tools)
    ledger = SqliteEffectLedger(bench.connection, bench.clock, LIMIT)
    loop = dataclasses.replace(
        in_memory(ModelByRequest(no_model), clock=bench.clock, tools=apps),
        log=bench.log,
        inbox=bench.inbox,
        outbox=SqliteOutbox(bench.connection, bench.clock, LIMIT),
        ledger=ledger,
    )
    sets = tuple(
        GrantedSet(f"{a.id}.all", "It.", (f"{a.id}__{tools[a.service]}",), a)
        for a in accounts
    )
    old = bench.context.own
    own = OwnParts(
        [
            old.get(KeptThings),
            things_with({"artifact": ArtifactReader(stores.library)}),
            ArtifactParts(stores.library),
            FileMakers({("document", "word"): make}),
            RunRecordParts(ledger, bench.blobs, None, frozenset()),
            SendParts(stores.sends, old.get(CommentsLink).artifacts.forms),
            HandedCallParts(lambda: sets, LIMIT),
            *more,
        ]
    )
    context = dataclasses.replace(bench.context, own=own)
    runner = ActRunner(context, bench.runner_parts, ACTS, LEVELS)
    return Desk(bench, apps, loop, context, runner, sets)


@pytest.fixture
def ready(tmp_path: Path) -> Desk:
    return desk(tmp_path, DRIVE, WORK, GMAIL, NOTION)


def test_a_press_asks_first_and_your_yes_sends_the_very_file(ready: Desk) -> None:
    session = ready.sent()
    assert ready.apps.done == []
    (asking,) = ready.shown()
    assert (asking.state, asking.account, asking.effect) == ("asking", "drive", None)
    ready.answers(session, "yes")
    ((tool, arguments),) = ready.apps.done
    assert (tool, arguments["title"]) == ("drive__save_copy", "Picnic plan")
    assert isinstance(arguments["file"], dict)
    file = handed_file(arguments["file"])
    assert file is not None and file.name == "Picnic plan.docx"
    assert run(ready.bench.blobs.get(file.file)) == WORD


def test_a_copy_that_is_there_says_where_and_can_be_undone(ready: Desk) -> None:
    ready.answers(ready.sent(), "yes")
    (sent,) = ready.shown()
    assert (sent.state, sent.version, sent.can_undo) == ("sent", 1, True)
    assert sent.link == "https://drive.google.com/open?id=f-1"
    assert sent.effect is not None


def test_a_copy_you_took_back_says_so(ready: Desk) -> None:
    ready.answers(ready.sent(), "yes")
    (sent,) = ready.shown()
    assert sent.effect is not None
    run(ready.loop.ledger.mark_undone(sent.effect, sent.effect))
    (back,) = ready.shown()
    assert (back.state, back.can_undo) == ("taken_back", False)


@pytest.mark.parametrize(("happened", "state"), [(True, "sent"), (False, "not_sent")])
def test_a_send_nobody_could_tell_of_is_as_you_said_after(
    ready: Desk, happened: bool, state: str
) -> None:
    ready.apps.answer = Failure("timeout", "unknown", "No answer came.", "test")
    ready.answers(ready.sent(), "yes")
    (lost,) = ready.shown()
    assert lost.state == "unknown" and lost.effect is not None
    run(ready.loop.ledger.resolve(lost.effect, Outcome(happened, "user", {})))
    assert ready.shown()[0].state == state


def test_your_no_sends_nothing_and_says_so(ready: Desk) -> None:
    ready.answers(ready.sent(), "no")
    (kept,) = ready.shown()
    assert (kept.state, kept.effect, kept.can_undo) == ("not_sent", None, False)
    assert ready.apps.done == []


def test_what_the_app_said_is_given_when_it_refused(ready: Desk) -> None:
    ready.apps.answer = ToolResult("The Drive API is off.", True, "none")
    ready.answers(ready.sent(), "yes")
    (kept,) = ready.shown()
    assert kept.state == "not_sent" and kept.why_not is not None
    assert (kept.why_not.text, kept.why_not.source) == (
        "The Drive API is off.",
        "outside",
    )


def test_a_send_that_no_run_has_taken_yet_is_starting(ready: Desk) -> None:
    assert isinstance(ready.presses(), dict)
    (waiting,) = ready.shown()
    assert (waiting.state, waiting.account) == ("starting", None)


def test_it_goes_to_the_account_you_picked(ready: Desk) -> None:
    ready.answers(ready.sent(account="drive2"), "yes")
    assert [tool for tool, _ in ready.apps.done] == ["drive2__save_copy"]
    (sent,) = ready.shown()
    assert sent.account == "drive2"


def test_a_page_for_notion_is_its_words(ready: Desk) -> None:
    ready.answers(ready.sent("notion"), "yes")
    page = {"properties": {"title": "Picnic plan"}, "content": "Bread"}
    assert ready.apps.done == [("notion__create_page", {"pages": [page]})]


def test_an_email_goes_to_whom_you_named_with_the_file(ready: Desk) -> None:
    ready.answers(ready.sent("gmail", people=(LEE,)), "yes")
    ((tool, arguments),) = ready.apps.done
    assert tool == "gmail__send_file"
    assert (arguments["to"], arguments["subject"]) == ([LEE], "Picnic plan")
    (sent,) = ready.shown()
    assert sent.to is not None and sent.to.text == LEE


@pytest.mark.parametrize(
    ("place", "people"), [("gmail", None), ("google_drive", (LEE,))]
)
def test_only_an_email_goes_to_people(
    ready: Desk, place: records.SendPlace, people: tuple[str, ...] | None
) -> None:
    refused(ready.presses(place, people=people), "bad_request")


def test_with_no_account_of_the_app_nothing_is_started(tmp_path: Path) -> None:
    without = desk(tmp_path, GMAIL)
    refused(without.presses(), "no_account")
    refused(without.presses("gmail", people=(LEE,), account="gmail7"), "no_account")
    assert without.shown() == ()


def test_with_all_work_kept_on_this_mac_nothing_is_started(ready: Desk) -> None:
    held = ready.context.settings.held
    held.put(dataclasses.replace(held.get(), keep_here=True))
    refused(ready.presses(), "all_kept_here")
    assert ready.shown() == ()


def test_a_version_that_never_was_is_not_sent(ready: Desk) -> None:
    refused(ready.presses(version=9), "no_such")


def test_the_same_press_again_sends_nothing_twice(ready: Desk) -> None:
    params = records.ArtifactSendParams(
        artifact=ARTIFACT, version=1, place="google_drive", request_id="req-again"
    )
    first = asyncio.run(ready.runner.run("artifact.send", params, CLIENT))
    assert asyncio.run(ready.runner.run("artifact.send", params, CLIENT)) == first
    assert len(ready.shown()) == 1


@pytest.mark.parametrize(
    ("place", "arguments", "link"),
    [
        ("notion", {"page_ids": ["1f-2a"]}, "https://www.notion.so/1f2a"),
        ("notion", {"page_ids": ["1", "2"]}, None),
        ("google_drive", {"fileId": "f-1&next=https://bad.example"}, None),
        ("google_drive", {}, None),
        ("gmail", {"id": "m-1"}, None),
    ],
)
def test_the_address_of_a_copy_is_made_from_its_plain_id_alone(
    place: records.SendPlace, arguments: JsonObject, link: str | None
) -> None:
    assert link_of(place, {"arguments": arguments}) == link


def test_an_artifact_that_waits_for_your_answer_is_not_deleted(ready: Desk) -> None:
    session = ready.sent()
    params = records.ArtifactDeleteParams(artifact=ARTIFACT, request_id="req-gone")
    kept = run(ready.runner.run("artifact.delete", params, CLIENT))
    assert isinstance(kept, Refusal) and kept.reason == "run_open"
    ready.answers(session, "no")
    done(run(ready.runner.run("artifact.delete", params, CLIENT)), ready.bench)


def emptied(ready: Desk) -> None:
    """Delete the document, and empty what is deleted."""
    kept = ready.context.own.get(KeptThings)
    assert run(kept.artifacts.store.delete(ARTIFACT, ByYou(CLIENT), "you")) is None
    things = run(kept.listed())
    assert not isinstance(things, Failure)
    now = utc_text(ready.bench.clock.now())
    assert not isinstance(run(kept.emptying(things, ByYou(CLIENT), now)), Failure)


def test_emptying_an_artifact_takes_every_word_of_its_sends(ready: Desk) -> None:
    session = ready.sent("notion")
    ready.answers(session, "yes")
    ready.card_is_shown()
    emptied(ready)
    assert run(ready.loop.events(session)) == ()
    assert titles(ready.bench) == []
    rows = ready.bench.connection.iterdump()
    assert not [row for row in rows if "Bread" in row]


def test_an_artifact_whose_card_is_still_to_be_shown_is_emptied_later(
    ready: Desk,
) -> None:
    session = ready.sent("notion")
    ready.answers(session, "yes")
    emptied(ready)
    assert run(ready.loop.events(session)) != ()
    assert titles(ready.bench) == [("artifact", "Picnic plan")]
