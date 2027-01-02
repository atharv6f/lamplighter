"""You see what you deleted, bring it back and empty it, through the act runner.

The stores of chats and folders are the real SQLite ones, as the service has
them. What a client then sees of a chat is read back through the fold.
"""

import dataclasses
from datetime import timedelta
from pathlib import Path

import pytest

from lamplighter.adapters.in_memory.memory_store import InMemoryMemoryStore
from lamplighter.adapters.sqlite import SqliteChangeStore, SqliteDeletedStore
from lamplighter.app.artifact_stores import ArtifactStores
from lamplighter.app.kept_things import DailyEmptier, EmptierParts, KeptThings
from lamplighter.app.link import MARKS
from lamplighter.app.link.deleted import CHAT_IS_GONE, deleted_list
from lamplighter.app.link.wire_memory import MemoryParts
from lamplighter.core import forgotten
from lamplighter.core.event_types import (
    SESSION_BROUGHT_BACK,
    SESSION_EMPTIED,
)
from lamplighter.ports import (
    AUDIT_FOLDER,
    ActChange,
    ArtifactAt,
    ByLamplighter,
    ByYou,
    Failure,
    JobPut,
    JobRemoval,
    MemoryItem,
    SavedAct,
    ScheduledJob,
    ThingChange,
    ThingName,
    service_session_id,
    to_plain,
    utc_text,
)
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import (
    Confirm,
    DeletedBringBackParams,
    DeletedEmptyParams,
    DeletedKind,
    DeletedListParams,
    DeletedListReturns,
    FolderRemoveParams,
    PresenceProof,
)
from tests.artifact_kit import ARTIFACT, YOU, new, text
from tests.artifact_kit import done as done_making
from tests.contract.test_memory_store import FISH, SISTER
from tests.link.test_manage_sessions import CHAT, CLIENT, Bench, chats_bench, run
from tests.saved_jobs_kit import jobs_on
from tests.schedule_kit import job
from tests.watch_kit import check_job

OTHER = "sess-other"


@pytest.fixture
def bench(tmp_path: Path) -> Bench:
    return chats_bench(tmp_path)


def listed(bench: Bench) -> DeletedListReturns:
    """Read the list as a client does."""
    found = run(deleted_list(bench.context, DeletedListParams()))
    assert isinstance(found, DeletedListReturns), found
    return found


def titles(bench: Bench) -> list[tuple[str, str]]:
    """Give each listed thing's kind and title, in the order listed."""
    return [(each.thing_kind, each.title) for each in listed(bench).things]


def bring_back(
    bench: Bench, kind: DeletedKind, thing_id: str, request_id: str = ""
) -> object:
    """Bring one thing back, under a new request id unless given one."""
    params = DeletedBringBackParams(
        thing_kind=kind, id=thing_id, request_id=request_id or bench.request()
    )
    return bench.act("deleted.bring_back", params)


def empty(bench: Bench, expect: str | None = None) -> object:
    """Empty the list as it is now, unless told another mark."""
    seen = listed(bench).rev if expect is None else expect
    params = DeletedEmptyParams(expect=seen, request_id=bench.request())
    asked = bench.act("deleted.empty", params)
    if not isinstance(asked, Refusal) or asked.challenge is None:
        return asked
    yes = Confirm(challenge=asked.challenge.id, proof=PresenceProof(by="touch_id"))
    return bench.act("deleted.empty", dataclasses.replace(params, confirm=yes))


def remove_folder(bench: Bench, folder: str) -> None:
    """Delete a folder."""
    params = FolderRemoveParams(folder=folder, request_id=bench.request())
    done(bench.act("folder.remove", params), bench)


def done(found: object, bench: Bench) -> None:
    """Check that an act was done, and answers at the log's head."""
    assert isinstance(found, dict), found
    assert found["at_pos"] == run(bench.log.head())


def gone(found: object) -> None:
    """Check that an act said the thing is not in the list."""
    assert isinstance(found, Refusal), found
    assert found.reason == "no_such"


def later(bench: Bench, **time: int) -> None:
    """Move the clock on."""
    bench.clock.wall += timedelta(**time)


def facts(bench: Bench, *items: MemoryItem) -> InMemoryMemoryStore:
    """Give the bench's memory, holding these facts."""
    store = bench.context.own.get(MemoryParts).store
    assert isinstance(store, InMemoryMemoryStore)
    for each in items:
        store.by_id[each.id] = each
    return store


def forget(bench: Bench, store: InMemoryMemoryStore, item: MemoryItem) -> None:
    """Forget a fact as the app does."""
    after = forgotten(item, "forgotten", utc_text(bench.clock.now()))
    changed = run(store.change(item, after, ByYou(CLIENT)))
    assert not isinstance(changed, Failure), changed


def artifact(bench: Bench) -> ArtifactStores:
    """Make an artifact, and give the stores that hold it."""
    stores = bench.context.own.get(KeptThings).artifacts
    done_making(run(stores.store.make(new(text(1, "Bread")))))
    return stores


def delete_artifact(bench: Bench, stores: ArtifactStores) -> None:
    """Delete the made artifact."""
    assert run(stores.store.delete(ARTIFACT, ByYou(CLIENT), "you")) is None


# The list.


def test_each_deleted_thing_is_listed_the_newest_first(bench: Bench) -> None:
    store = facts(bench, FISH)
    bench.started(CHAT)
    bench.rename(CHAT, "Paint colors")
    garden = bench.folder("Garden")
    assert titles(bench) == []
    bench.delete(CHAT)
    later(bench, minutes=1)
    forget(bench, store, FISH)
    later(bench, minutes=1)
    delete_artifact(bench, artifact(bench))
    later(bench, minutes=1)
    remove_folder(bench, garden)
    assert titles(bench) == [
        ("folder", "Garden"),
        ("artifact", "Picnic plan"),
        ("fact", FISH.text),
        ("chat", "Paint colors"),
    ]
    assert listed(bench).things[0].deleted_at == utc_text(bench.clock.now())


def test_the_mark_is_the_list_s_and_moves_with_it(bench: Bench) -> None:
    async def mark() -> object:
        return await MARKS["deleted"](bench.context)

    nothing = listed(bench).rev
    assert run(mark()) == nothing
    bench.started(CHAT)
    bench.delete(CHAT)
    assert run(mark()) == listed(bench).rev != nothing
    bring_back(bench, "chat", CHAT)
    assert run(mark()) == nothing


# Bringing back.


def test_a_chat_comes_back_as_it_was(bench: Bench) -> None:
    bench.started(CHAT)
    bench.save(CHAT, "note", {"text": "made up"})
    trips = bench.folder("Trips")
    bench.rename(CHAT, "Porto trip")
    bench.file(CHAT, trips)
    before = bench.shown(CHAT)
    bench.delete(CHAT)
    done(bring_back(bench, "chat", CHAT), bench)
    assert bench.shown(CHAT) == before
    assert titles(bench) == []
    service = run(bench.log.tail(0, 100))
    assert not isinstance(service, Failure)
    (back,) = [each for each in service if each.type == SESSION_BROUGHT_BACK]
    assert back.payload == {"session": CHAT}


def test_a_chat_comes_back_with_its_helpers(bench: Bench) -> None:
    bench.started(CHAT)
    bench.helper("sess-help", CHAT)
    before = [run(bench.log.read(each, 0)) for each in (CHAT, "sess-help")]
    bench.delete(CHAT)
    assert run(bench.log.read("sess-help", 0)) == ()
    done(bring_back(bench, "chat", CHAT), bench)
    assert [run(bench.log.read(each, 0)) for each in (CHAT, "sess-help")] == before
    assert of_service(bench, SESSION_BROUGHT_BACK) == [CHAT, "sess-help"]


def of_service(bench: Bench, kind: str) -> list[object]:
    """Give the session each event of this kind names, in the service's own session."""
    found = run(bench.log.read(service_session_id(), 0))
    assert not isinstance(found, Failure), found
    return [each.payload["session"] for each in found if each.type == kind]


def test_a_chat_whose_folder_is_gone_comes_back_in_none(bench: Bench) -> None:
    bench.started(CHAT)
    trips = bench.folder("Trips")
    bench.file(CHAT, trips)
    bench.delete(CHAT)
    remove_folder(bench, trips)
    done(bring_back(bench, "chat", CHAT), bench)
    assert bench.shown(CHAT).folder is None


def test_a_folder_comes_back_with_the_chats_that_are_in_no_folder(
    bench: Bench,
) -> None:
    chats = (CHAT, OTHER, "sess-moved", "sess-gone")
    trips = bench.folder("Trips")
    for chat in chats:
        bench.started(chat)
        bench.file(chat, trips)
    remove_folder(bench, trips)
    work = bench.folder("Work")
    bench.file("sess-moved", work)
    bench.delete("sess-gone")
    done(bring_back(bench, "folder", trips), bench)
    assert [bench.shown(chat).folder for chat in chats[:3]] == [trips, trips, work]
    changes = changes_of(bench, ThingName("folder", trips))
    assert (changes[-1].what, changes[-1].by) == ("brought_back", ByYou(CLIENT))
    # The chat deleted since kept no place in the folder of its own.
    done(bring_back(bench, "chat", "sess-gone"), bench)
    assert bench.shown("sess-gone").folder is None


def changes_of(bench: Bench, name: ThingName) -> tuple[ThingChange, ...]:
    """Give every change of a folder or a job."""
    found = run(SqliteChangeStore(bench.connection).of(name))
    assert not isinstance(found, Failure), found
    return found


def delete_job(bench: Bench, setup: ScheduledJob) -> None:
    """Save a job, and delete it with the change `job.remove` makes."""
    at = utc_text(bench.clock.now())
    put = ActChange(put_job=JobPut(setup, None, ByYou(CLIENT)))
    act = SavedAct("req-job-put", "job.save", "a" * 64, {}, at)
    saved = run(bench.runner_parts.acts.save(act, put))
    assert not isinstance(saved, Failure), saved
    remove_job(bench, setup.id, "req-job-gone")


def remove_job(bench: Bench, job_id: str, request_id: str) -> None:
    """Delete a job that is saved."""
    at = utc_text(bench.clock.now())
    gone = ActChange(remove_job=JobRemoval(job_id, ByYou(CLIENT)))
    act = SavedAct(request_id, "job.remove", "a" * 64, {}, at)
    saved = run(bench.runner_parts.acts.save(act, gone))
    assert not isinstance(saved, Failure), saved


def test_a_job_comes_back_paused_as_it_was(bench: Bench) -> None:
    paused_at = utc_text(bench.clock.now())
    setup = dataclasses.replace(job("notes"), name="My notes", paused_at=paused_at)
    delete_job(bench, setup)
    assert titles(bench) == [("job", "My notes")]
    done(bring_back(bench, "job", "notes"), bench)
    assert jobs_on(bench.connection) == (setup,)
    assert titles(bench) == []
    back = changes_of(bench, ThingName("job", "notes"))[-1]
    assert (back.what, back.by) == ("brought_back", ByYou(CLIENT))


def test_a_check_comes_back_only_while_its_chat_is_there(bench: Bench) -> None:
    bench.started(CHAT)
    check = dataclasses.replace(check_job(), from_chat=CHAT)
    delete_job(bench, check)
    done(bring_back(bench, "job", check.id), bench)
    assert jobs_on(bench.connection) == (check,)

    remove_job(bench, check.id, "req-again")
    bench.delete(CHAT)
    refused = bring_back(bench, "job", check.id)
    assert isinstance(refused, Refusal) and refused.message.text == CHAT_IS_GONE
    done(bring_back(bench, "chat", CHAT), bench)
    done(bring_back(bench, "job", check.id), bench)
    assert jobs_on(bench.connection) == (check,)


def test_an_emptied_job_leaves_none_of_its_words(bench: Bench) -> None:
    delete_job(bench, dataclasses.replace(job("notes"), name="My notes"))
    done(empty(bench), bench)
    gone(bring_back(bench, "job", "notes"))
    assert "My notes" not in "".join(bench.connection.iterdump())
    changes = changes_of(bench, ThingName("job", "notes"))
    assert [each.what for each in changes] == ["made", "deleted", "emptied"]


@pytest.mark.parametrize("status", ["active", "quarantined"])
def test_a_fact_comes_back_as_it_was_held(bench: Bench, status: str) -> None:
    held = dataclasses.replace(SISTER, status="quarantined", reason="inferred")
    item = FISH if status == "active" else held
    store = facts(bench, item)
    forget(bench, store, item)
    done(bring_back(bench, "fact", item.id), bench)
    back = run(store.get(item.id))
    assert isinstance(back, MemoryItem)
    assert (back.text, back.status) == (item.text, status)
    assert titles(bench) == []


def test_an_artifact_comes_back_with_its_parts(bench: Bench) -> None:
    stores = artifact(bench)
    before = run(stores.library.get(ARTIFACT))
    delete_artifact(bench, stores)
    # A second press, from another window, finds it back.
    for _ in range(2):
        done(bring_back(bench, "artifact", ARTIFACT), bench)
        assert run(stores.library.get(ARTIFACT)) == before
    assert titles(bench) == []
    changes = changes_of(bench, ThingName("artifact", ARTIFACT))
    assert [(each.what, each.by) for each in changes] == [
        ("made", YOU),
        ("deleted", ByYou(CLIENT)),
        ("brought_back", ByYou(CLIENT)),
    ]


def test_a_thing_not_in_the_list_is_not_brought_back(bench: Bench) -> None:
    store = facts(bench, FISH)
    bench.started(CHAT)
    for kind, thing_id in (
        ("chat", CHAT),
        ("chat", "has space"),
        ("folder", "f-gone"),
        ("fact", FISH.id),
        ("fact", "m-000000000000"),
        ("artifact", ARTIFACT),
    ):
        gone(bring_back(bench, kind, thing_id))  # type: ignore[arg-type]
    assert store.by_id[FISH.id] == FISH


def test_a_repeat_gives_the_first_answer(bench: Bench) -> None:
    store = facts(bench, FISH)
    bench.started(CHAT)
    bench.delete(CHAT)
    forget(bench, store, FISH)
    for kind, thing_id in (("chat", CHAT), ("fact", FISH.id)):
        for _ in range(2):
            done(bring_back(bench, kind, thing_id, f"req-back-{kind}"), bench)  # type: ignore[arg-type]


# Emptying.


def test_emptying_leaves_nothing_to_bring_back(bench: Bench, tmp_path: Path) -> None:
    store = facts(bench, FISH)
    put = run(bench.blobs.put(b"a made-up image", "image/png"))
    assert not isinstance(put, Failure), put
    garden = bench.folder("Garden")
    bench.started(CHAT)
    bench.save(CHAT, "note", {"file": to_plain(put)})
    bench.delete(CHAT)
    packets = tmp_path / AUDIT_FOLDER / CHAT
    packets.mkdir(parents=True)
    remove_folder(bench, garden)
    forget(bench, store, FISH)
    artifacts = artifact(bench)
    delete_artifact(bench, artifacts)
    answer = empty(bench)
    done(answer, bench)
    assert isinstance(answer, dict) and answer["emptied"] == 4
    assert titles(bench) == []
    gone(bring_back(bench, "chat", CHAT))
    gone(bring_back(bench, "folder", garden))
    gone(bring_back(bench, "fact", FISH.id))
    gone(bring_back(bench, "artifact", ARTIFACT))
    assert store.by_id[FISH.id].text == ""
    assert run(artifacts.library.get(ARTIFACT)) is None
    # The answer to the act that made a folder names it, until it is dropped
    # with every other old answer.
    left = [row for row in bench.connection.iterdump() if "act_requests" not in row]
    assert "Garden" not in "".join(left)
    # The files only the chat used are given to the sweep.
    run(bench.sweeping(0.0))
    (told,) = bench.swept
    assert put.sha256 in told
    assert not packets.exists()


def test_a_chat_s_helpers_are_emptied_with_it(bench: Bench, tmp_path: Path) -> None:
    bench.started(CHAT)
    bench.helper("sess-help", CHAT)
    packets = tmp_path / AUDIT_FOLDER / "sess-help"
    packets.mkdir(parents=True)
    bench.delete(CHAT)
    done(empty(bench), bench)
    assert "What the helper found." not in "".join(bench.connection.iterdump())
    assert not packets.exists()
    assert of_service(bench, SESSION_EMPTIED) == [CHAT, "sess-help"]


def test_a_chat_deleted_before_its_helpers_went_with_it_can_be_emptied(
    bench: Bench,
) -> None:
    bench.started(CHAT)
    bench.delete(CHAT)
    bench.connection.execute("UPDATE deleted_things SET kept = '{\"folder\":null}'")
    done(empty(bench), bench)
    assert of_service(bench, SESSION_EMPTIED) == [CHAT]


def test_a_list_that_changed_since_you_saw_it_is_not_emptied(bench: Bench) -> None:
    bench.started(CHAT)
    bench.started(OTHER)
    bench.delete(CHAT)
    seen = listed(bench).rev
    bench.delete(OTHER)
    refused = empty(bench, expect=seen)
    assert isinstance(refused, Refusal) and refused.reason == "changed_since_shown"
    assert len(listed(bench).things) == 2


def test_an_artifact_brought_back_as_the_list_was_read_is_not_emptied(
    bench: Bench,
) -> None:
    stores = artifact(bench)
    delete_artifact(bench, stores)
    kept = bench.context.own.get(KeptThings)
    things = run(kept.listed())
    assert not isinstance(things, Failure), things
    done(bring_back(bench, "artifact", ARTIFACT), bench)
    emptying = run(kept.emptying(things, ByYou(CLIENT), "2026-01-01T00:00:00.000Z"))
    assert emptying == ActChange()
    assert isinstance(run(stores.library.get(ARTIFACT)), ArtifactAt)


# After 30 days.


def emptier(bench: Bench) -> DailyEmptier:
    """Give the service's daily emptying, on the bench's stores."""
    parts = bench.runner_parts
    kept = bench.context.own.get(KeptThings)
    return DailyEmptier(
        EmptierParts(kept, parts.acts, bench.clock, parts.lock, lambda: None)
    )


def test_a_fact_forgotten_before_deletes_were_noted_is_emptied_only_by_you(
    bench: Bench,
) -> None:
    old = forgotten(FISH, "forgotten", "2026-01-01T00:00:00.000Z")
    store = facts(bench, old)
    assert run(emptier(bench)(0.0)) is None
    assert store.by_id[FISH.id] == old
    done(empty(bench), bench)
    assert store.by_id[FISH.id].text == ""


def test_the_daily_emptying_clears_the_log_file_and_wakes_what_shows_it(
    bench: Bench,
) -> None:
    called: list[str] = []

    def cleared() -> bool:
        called.append("cleared")
        return True

    parts = bench.runner_parts
    kept = dataclasses.replace(bench.context.own.get(KeptThings), clear_log=cleared)
    tick = DailyEmptier(
        EmptierParts(
            kept, parts.acts, bench.clock, parts.lock, lambda: called.append("told")
        )
    )
    assert run(tick(0.0)) is None
    assert called == []
    bench.started(CHAT)
    bench.delete(CHAT)
    later(bench, days=30)
    assert run(tick(0.0)) is None
    assert called == ["cleared", "told"]


def test_a_thing_is_emptied_on_the_day_its_30_days_are_over(bench: Bench) -> None:
    store = facts(bench, FISH)
    garden = bench.folder("Garden")
    bench.started(CHAT)
    bench.started(OTHER)
    bench.delete(CHAT)
    remove_folder(bench, garden)
    forget(bench, store, FISH)
    delete_artifact(bench, artifact(bench))
    later(bench, days=1)
    bench.delete(OTHER)
    tick = emptier(bench)
    later(bench, days=28)
    assert run(tick(0.0)) is None
    assert len(listed(bench).things) == 5
    later(bench, days=1)
    assert run(tick(0.0)) is None
    assert [each.id for each in listed(bench).things] == [OTHER]
    events = run(bench.log.tail(0, 100))
    assert not isinstance(events, Failure)
    assert [e.payload for e in events if e.type == SESSION_EMPTIED] == [
        {"session": CHAT}
    ]
    changes = run(SqliteChangeStore(bench.connection).of(ThingName("folder", garden)))
    assert isinstance(changes, tuple)
    assert (changes[-1].what, changes[-1].by) == ("emptied", ByLamplighter())
    changes = changes_of(bench, ThingName("artifact", ARTIFACT))
    assert (changes[-1].what, changes[-1].by) == ("emptied", ByLamplighter())
    assert store.by_id[FISH.id].status == "emptied"


def test_the_emptying_is_done_once_a_day_and_again_after_a_start(
    bench: Bench,
) -> None:
    tick = emptier(bench)
    assert run(tick(0.0)) is None
    bench.started(CHAT)
    bench.delete(CHAT)
    # The delete is made to look old, so a second look today would take it.
    bench.connection.execute(
        "UPDATE deleted_things SET deleted_at = '2026-01-01T00:00:00.000Z'"
    )
    assert run(tick(0.0)) is None
    assert titles(bench) != []
    assert run(emptier(bench)(0.0)) is None
    assert titles(bench) == []


def test_an_emptied_chat_s_id_is_never_used_again(bench: Bench) -> None:
    bench.started(CHAT)
    bench.delete(CHAT)
    done(empty(bench), bench)
    name = ThingName("chat", CHAT)
    left = run(SqliteDeletedStore(bench.connection).get(name))
    assert not isinstance(left, Failure) and left is not None
    payload: JsonObject = {"session": CHAT, "name": "Again"}
    with pytest.raises(AssertionError, match="was deleted"):
        bench.save(CHAT, "session_named", payload)
    gone(bench.rename(CHAT, "Again"))
