"""The running service: work waits for a sign-in, one notice says so, all goes on."""

import asyncio
import dataclasses
from pathlib import Path

from lamplighter.adapters import FakeBroker, ScriptedReply
from lamplighter.app.chat import Connectors, Tooling
from lamplighter.app.config import Config
from lamplighter.app.job_ticker import JOBS_FILE
from lamplighter.app.joined_tools import JoinedTools
from lamplighter.app.service import run_service
from lamplighter.core import GrantedSet
from lamplighter.ports import BlobStore, ModelRequest, TextPart, ToolCallPart
from tests.mail_kit import READ, SEND, Mail, listing
from tests.model_by_request import assistant_turns
from tests.saved_notices import notices_in
from tests.service_kit import (
    Served,
    ended,
    sent_starting,
    served,
    stop_politely,
    until_in_time,
)
from tests.test_service_jobs import JOBS

MAIL = GrantedSet("mail", "Made-up mail.", (READ, SEND))


def lists_until_it_can(request: ModelRequest) -> ScriptedReply:
    """Open the account in a chat, list the mail until that works, then answer."""
    turn = assistant_turns(request)
    if "open_mail" in [tool.name for tool in request.tools] and turn == 0:
        return ScriptedReply((ToolCallPart("c0", "open_mail", {}),), "tool_calls")
    if "One made-up mail." in str(request.messages):
        return ScriptedReply((TextPart("Answer 1."),), "end")
    return ScriptedReply((listing(f"c{turn}"),), "tool_calls")


def with_mail(made: Served, mail: Mail, broker: FakeBroker) -> None:
    """Give the service's runs a made-up mail account that needs a sign-in."""
    plain = made.parts.tooling
    connectors = Connectors((MAIL,), broker=broker, signed_in=frozenset({"mail"}))

    def tooling(each: Config, blobs: BlobStore) -> Tooling:
        base = plain(each, blobs)
        tools = JoinedTools(base.tools, mail)
        return dataclasses.replace(base, tools=tools, connectors=connectors)

    made.parts = dataclasses.replace(made.parts, tooling=tooling)


def test_a_chat_and_a_job_wait_with_one_notice_and_go_on_after_the_sign_in(
    short_tmp: Path,
) -> None:
    made = served(short_tmp, lists_until_it_can)
    mail, broker = Mail(), FakeBroker({"mail": ()})
    with_mail(made, mail, broker)
    (made.folder / JOBS_FILE).write_text(JOBS + f'connector_tools = ["{READ}"]\n')

    def job_waits() -> bool:
        # The job is due, as only its start asks this of the sign-in.
        return ("ensure_fresh", "mail") in broker.calls

    async def scene() -> int:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        made.api.message("List my made-up mail.")
        await until_in_time(lambda: bool(mail.asked), made.clock, "ask the account")
        # The chat's own wait is told, before the job is due.
        for _ in range(60):
            await made.clock.advance(1.0)
        told = [each.notice_kind for each in await notices_in(made)]
        assert told.count("connector") == 1 and not job_waits()
        await until_in_time(job_waits, made.clock, "have the job wait")
        # A few ticks more, each of which finds the same work waiting.
        for _ in range(60):
            await made.clock.advance(1.0)
        assert sent_starting(made.api, "Answer 1.") == [] and len(mail.asked) == 1
        mail.refused = None
        broker.sign_in("mail", ("made-up-token",), made.clock.now())
        await until_in_time(
            lambda: len(sent_starting(made.api, "Answer 1.")) == 2,
            made.clock,
            "answer the chat and do the job",
        )
        stop_politely()
        return await ended(running)

    assert asyncio.run(scene()) == 0
    told = asyncio.run(notices_in(made))
    said = [each.text.text for each in told if each.notice_kind == "connector"]
    assert len(said) == 1 and said[0].startswith("mail needs you to sign in again")
    # The one refused call, then one for the chat and one for the job.
    assert mail.asked == [READ] * 3


def test_a_job_that_waits_alone_is_told_once(short_tmp: Path) -> None:
    made = served(short_tmp, lists_until_it_can)
    mail, broker = Mail(), FakeBroker({"mail": ()})
    with_mail(made, mail, broker)
    (made.folder / JOBS_FILE).write_text(JOBS + f'connector_tools = ["{READ}"]\n')

    async def scene() -> int:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        await until_in_time(
            lambda: ("ensure_fresh", "mail") in broker.calls,
            made.clock,
            "have the job wait",
        )
        for _ in range(60):
            await made.clock.advance(1.0)
        stop_politely()
        return await ended(running)

    assert asyncio.run(scene()) == 0
    told = [each.notice_kind for each in asyncio.run(notices_in(made))]
    assert told.count("connector") == 1 and mail.asked == []
