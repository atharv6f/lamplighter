"""Saved chats to link, and a link context that looks them up."""

from dataclasses import replace

from lamplighter.adapters.sqlite import (
    SqliteArtifactLibrary,
    SqliteArtifactStore,
    SqliteChangeStore,
    SqliteDeletedStore,
    SqliteJobLedger,
    SqliteJobStore,
    SqliteLinkStore,
)
from lamplighter.app.link import OwnParts
from lamplighter.app.link.chat_links import ChatLinkParts
from lamplighter.app.link.configs import VersionStores
from lamplighter.app.link.files import FileParts
from lamplighter.app.link.images import ImageParts
from lamplighter.app.link.session_shelf import SessionShelf
from lamplighter.app.link.wire_memory import MemoryParts
from lamplighter.app.link.wire_models import ModelsParts
from lamplighter.app.readers import ArtifactReader, ChatReader, FactReader, JobReader
from lamplighter.ports import (
    RUN_END,
    RUN_STARTED,
    USER_MESSAGE,
    ByYou,
    Failure,
    JobPut,
    MemoryItem,
    NewArtifact,
    ScheduledJob,
    inbound_event_id,
    run_asker,
)
from lamplighter.ports.json_value import JsonObject
from tests.artifact_kit import PLAIN, YOU
from tests.link.chat_kit import ChatBench, run
from tests.link.memory_link import memory_bench
from tests.things_kit import things_with

TRIP = "sess-trip"
LINK = f"lamplighter://chat/{TRIP}"


def link_bench(bench: ChatBench, *facts: MemoryItem) -> ChatBench:
    """Give the bench with chats and these facts to look up."""
    own = bench.context.own
    memory = memory_bench(*facts).context.own.get(MemoryParts)
    artifacts = SqliteArtifactLibrary(bench.connection)
    jobs = SqliteJobStore(bench.connection)
    rows, changes = (
        SqliteJobLedger(bench.connection),
        SqliteChangeStore(bench.connection),
    )
    deleted = SqliteDeletedStore(bench.connection)
    things = things_with(
        {
            "chat": ChatReader(bench.log, deleted),
            "fact": FactReader(memory.store),
            "job": JobReader(jobs, deleted, rows, changes),
            "artifact": ArtifactReader(artifacts),
        }
    )
    parts = [
        bench.parts,
        own.get(ImageParts),
        own.get(FileParts),
        SessionShelf(),
        ChatLinkParts(SqliteLinkStore(bench.connection), memory.store, artifacts, jobs),
        things,
        own.get(VersionStores),
        own.get(ModelsParts),
    ]
    bench.context = replace(bench.context, own=OwnParts(parts))
    return bench


def artifact_made(bench: ChatBench, title: str, kept_here: bool = False) -> str:
    """Save an artifact with no part in it, and give its id."""
    store = SqliteArtifactStore(bench.connection, bench.clock, 1_000_000)
    artifact_id = f"a-{len(title):012x}"
    asker = run_asker(kept_here)
    new = NewArtifact(artifact_id, "document", title, PLAIN, (), YOU, asker, False)
    assert not isinstance(run(store.make(new)), Failure)
    return artifact_id


def set_up(bench: ChatBench, job: ScheduledJob, at: str) -> None:
    """Save the job as you set it up at this time."""
    put = JobPut(job, None, ByYou("mac"))
    assert run(SqliteJobStore(bench.connection).put(put, at)) is None


def answered(
    bench: ChatBench,
    chat: str,
    said: str,
    reply: str,
    kept_here: bool = False,
    native_id: str | None = None,
) -> None:
    """Save one whole turn of the chat, which starts it when it has none."""
    payload: JsonObject = {
        "text": said,
        "outside": False,
        "sent_at": "2026-11-26T07:35:12.345Z",
        "received_at": "2026-11-26T07:35:12.345Z",
        "job_id": None,
        "repair": None,
    }
    go_on(bench, chat, payload, reply, kept_here, native_id)


def go_on(
    bench: ChatBench,
    chat: str,
    message: JsonObject,
    reply: str,
    kept_here: bool = False,
    native_id: str | None = None,
) -> None:
    """Save one whole turn of the chat whose message has this payload."""
    if not bench.events(chat):
        bench.started(chat)
    number = len(bench.events(chat))
    run_id = f"{chat}-{number}"
    started: JsonObject = {
        "config_id": "config-1",
        "code_revision": "0a1b2c3",
        "trigger": "message",
        "attempt": 0,
        "kept_here": kept_here,
        "check": {"name": "none"},
    }
    bench.save(chat, RUN_STARTED, started, run_id=run_id)
    default = "m-linked" if "links" in message else run_id
    event_id = inbound_event_id("terminal", native_id or default)
    bench.save(chat, USER_MESSAGE, message, run_id=run_id, event_id=event_id)
    ready: JsonObject = {
        "text": reply,
        "kind": "reply",
        "run_reason": "done",
        "run_detail": "",
        "held": False,
        "repair": False,
        "own_text": None,
        "footer": None,
        "differs": False,
    }
    bench.save(chat, "reply_ready", ready, run_id=run_id)
    done: JsonObject = {"reason": "done", "detail": "", "second_look": []}
    bench.save(chat, RUN_END, done, run_id=run_id)
