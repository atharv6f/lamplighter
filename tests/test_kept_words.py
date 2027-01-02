"""No tool the service gives a paid run lets out words that are kept on this Mac.

The tools come from the service, so a new one fails here until it has a case.
"""

import asyncio
import dataclasses
from pathlib import Path

from lamplighter.app.chat import Tooling
from lamplighter.app.service import ServiceStores
from lamplighter.core.event_types import (
    READ_VERSION,
    REPLY_READY,
    SESSION_STARTED,
    USER_MESSAGE,
)
from lamplighter.ports import (
    RUN_STARTED,
    Failure,
    JobPut,
    JsonObject,
    NewEvent,
    ToolResult,
    inbound_event_id,
)
from tests.memory_kit import YOU
from tests.schedule_kit import job
from tests.service_kit import served
from tests.test_service_jobs import both_toolings

AT = "2026-11-26T07:35:12.000Z"
SECRET = "marzipan"
CHAT = "sess-kept"
JOB = "bake-marzipan"

# Each way a tool can be asked for what is kept, by its name.
ASKED: dict[str, tuple[JsonObject, ...]] = {
    "search_chats": ({"words": SECRET},),
    "read_chat": ({"chat": CHAT}, {"chat": CHAT, "find": SECRET}),
    "look_at_use": (
        {"count": "messages", "by": "chat"},
        {"count": "messages", "by": "chat", "only": {"about": SECRET}},
    ),
    "look_at_jobs": ({"show": "all"}, {"show": "setup", "job": JOB}),
}
# These name a job to act on, or could name one. `test_job_changing.py`,
# `test_job_offering.py`, `test_job_starting.py` and the two tests of a check's tools
# check that one kept here is to a paid run as one that never was.
ACTS_ON_A_JOB = {
    "change_check",
    "change_job",
    "offer_from_now_on",
    "run_job",
    "set_up_check",
}
# These are about Lamplighter's own pages, which only a service that runs can read.
# `own_pages/test_kept_here.py` checks that they tell a paid run of nothing kept.
OWN_PAGES = {"look_at_lamplighter", "change_lamplighter"}
# These give back nothing that a chat, a job or a fact holds.
TELLS_NOTHING_SAVED = {
    "change_skill",
    "current_time",
    "propose_job",
    "propose_skill",
    "wait",
}


async def _save_kept(stores: ServiceStores) -> None:
    """Save a chat and a job that a model on this Mac worked in."""
    place: JsonObject = {"channel": "mac", "conversation": CHAT, "mode": "auto"}
    said: JsonObject = {"text": f"My {SECRET} is in the tin.", "outside": False}
    reply: JsonObject = {"text": f"The {SECRET} it is.", "kind": "reply", "held": False}
    began, run, told, answered = (
        NewEvent(kind, READ_VERSION[kind], payload, AT)
        for kind, payload in (
            (SESSION_STARTED, place),
            (RUN_STARTED, {"kept_here": True, "trigger": "message"}),
            (USER_MESSAGE, said),
            (REPLY_READY, reply),
        )
    )
    run = dataclasses.replace(run, run_id="run-kept")
    told = dataclasses.replace(told, event_id=inbound_event_id("mac", "n-1"))
    begun = (began, run, told, answered)
    saved = await stores.stores.log.append(CHAT, begun, 0)
    assert not isinstance(saved, Failure), saved
    kept = dataclasses.replace(job(JOB), name=f"Bake the {SECRET}", kept_here=True)
    assert await stores.saved_jobs.put(JobPut(kept, None, YOU), AT) is None


async def _answers(tooling: Tooling) -> dict[str, list[str]]:
    """Give the words each tool answers its cases with, for the model."""
    found: dict[str, list[str]] = {}
    for name, cases in ASKED.items():
        for arguments in cases:
            got = await tooling.tools.call(name, arguments)
            assert isinstance(got, ToolResult), got
            found.setdefault(name, []).append(got.text)
    return found


def test_each_tool_of_the_service_has_a_case_here(short_tmp: Path) -> None:
    stores, paid, _ = both_toolings(served(short_tmp))
    stores.connection.close()
    names = {entry.spec.name for entry in paid.tools.list_tools()}
    assert names == set(ASKED) | ACTS_ON_A_JOB | OWN_PAGES | TELLS_NOTHING_SAVED


def test_no_tool_gives_a_paid_run_a_word_that_is_kept_here(short_tmp: Path) -> None:
    stores, paid, here = both_toolings(served(short_tmp))

    async def scene() -> tuple[dict[str, list[str]], dict[str, list[str]]]:
        await _save_kept(stores)
        # The paid run asks first, so nothing it is told comes from a change.
        return await _answers(paid), await _answers(here)

    to_paid, to_here = asyncio.run(scene())
    stores.connection.close()
    for name, texts in to_paid.items():
        for text, asked in zip(texts, ASKED[name], strict=True):
            # It may say again what it was asked for, and nothing more.
            for word in (f"The {SECRET}", f"My {SECRET}", f"Bake the {SECRET}"):
                assert word not in text, (name, asked, text)
    # Each ask does find what is kept for a run on this Mac.
    assert not [name for name in ASKED if to_paid[name] == to_here[name]]
    assert f"The {SECRET}" in "".join(to_here["search_chats"] + to_here["read_chat"])
    assert f"Bake the {SECRET}" in "".join(to_here["look_at_jobs"])
    assert f"My {SECRET}" in "".join(to_here["look_at_use"])
