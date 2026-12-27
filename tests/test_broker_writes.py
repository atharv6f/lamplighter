"""A sign-in's save and a sign-out through the broker, and the old grant's end."""

import asyncio
import fcntl
import os
import threading
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest

from lamplighter.adapters.broker import (
    OAuthBroker,
    SavedSignIn,
    ServerSignIn,
    SignInWritten,
)
from lamplighter.adapters.broker.item import (
    OAuthItem,
    bound_values,
    decoded,
    item_name,
)
from lamplighter.ports import (
    Failure,
    FailureKind,
    OAuthSignIn,
    Secret,
    StaticSignIn,
    utc_text,
)
from tests.broker_world import (
    CLIENT_SECRET,
    FIRST_REFRESH,
    HTTP,
    LOCAL,
    REVOKE_URL,
    SIGN_IN,
    TOKEN_URL,
    World,
    oauth_item,
    static_item,
)
from tests.fake_clock import START

# An item keeps its time to the millisecond.
SINCE = datetime.fromisoformat(utc_text(START))
ELSEWHERE = "https://elsewhere.invalid/revoke"
# What each sign-out says when another server may share the client.
KEPT = (
    "so the token of notes was not revoked. It stays valid at the service until"
    " it expires or you remove the app's access there."
)
DYNAMIC = replace(
    SIGN_IN,
    client="dynamic",
    client_secret=False,
    registration_endpoint="https://auth.example.invalid/register",
    revocation_endpoint=REVOKE_URL,
)
NEW_REFRESH = "made-up-refresh-new"


def new_item(**changes: object) -> OAuthItem:
    return oauth_item(
        refresh_token=Secret("connector_notes_refresh", NEW_REFRESH), **changes
    )


def servers(sign_in: OAuthSignIn = DYNAMIC) -> dict[str, ServerSignIn]:
    return {
        "notes": ServerSignIn(HTTP, sign_in),
        "files": ServerSignIn(HTTP, replace(sign_in, resource="https://x.invalid/")),
    }


def alone(sign_in: OAuthSignIn = DYNAMIC) -> dict[str, ServerSignIn]:
    """Only notes, so no other server at its issuer may share its client."""
    return {"notes": ServerSignIn(HTTP, sign_in)}


def saved_refresh(world: World) -> str:
    item = decoded("notes", world.secrets.saved[item_name("notes")])
    assert isinstance(item, OAuthItem)
    return item.refresh_token.reveal()


def save(
    world: World, item: OAuthItem, sign_in: OAuthSignIn = DYNAMIC
) -> SignInWritten | Failure:
    return asyncio.run(world.broker(servers(sign_in)).save_sign_in("notes", item))


def test_a_sign_in_is_saved_and_the_dynamic_client_s_old_grant_revoked(
    tmp_path: Path,
) -> None:
    world = World(tmp_path, oauth_item(client_secret=None))
    assert save(world, new_item(client_secret=None)) == SignInWritten(None)
    assert saved_refresh(world) == NEW_REFRESH
    assert world.endpoint.urls == [REVOKE_URL]
    assert world.endpoint.forms == [
        {
            "token": FIRST_REFRESH,
            "token_type_hint": "refresh_token",
            "client_id": "made-up-client",
        }
    ]


def test_a_typed_client_s_old_grant_is_never_revoked_and_said_to_hold(
    tmp_path: Path,
) -> None:
    world = World(tmp_path, oauth_item())
    assert save(world, new_item(), SIGN_IN) == SignInWritten(
        "The client of notes is one you typed, which other servers may share, so"
        " its old sign-in was not revoked. It stays valid at the service until it"
        " expires or you remove the app's access there."
    )
    assert saved_refresh(world) == NEW_REFRESH
    assert world.endpoint.urls == []


NONE_READ = (
    "No old sign-in of notes could be read before the new one was saved, so none"
    " was revoked. If one was saved, it stays valid at its service until it"
    " expires."
)


def test_a_first_sign_in_says_no_old_one_could_be_read(tmp_path: Path) -> None:
    # A missing item reads as a locked Keychain does, so the line is said.
    world = World(tmp_path, None)
    assert save(world, new_item()) == SignInWritten(NONE_READ)
    assert world.endpoint.urls == []


def test_the_same_refresh_token_given_again_is_not_revoked(tmp_path: Path) -> None:
    world = World(tmp_path, oauth_item(client_secret=None))
    assert save(world, oauth_item(client_secret=None)) == SignInWritten(None)
    assert world.endpoint.urls == []


ANOTHER_PLACE = (
    "The old sign-in of notes was made for another place in its file, so it was"
    " not revoked. It stays valid at its service until it expires."
)


def test_an_old_item_made_for_another_place_is_never_sent(tmp_path: Path) -> None:
    world = World(
        tmp_path,
        oauth_item(bound={**oauth_item().bound, "issuer": "https://x.invalid"}),
    )
    assert save(world, new_item()) == SignInWritten(ANOTHER_PLACE)
    assert saved_refresh(world) == NEW_REFRESH
    assert world.endpoint.urls == []


@pytest.mark.parametrize("call", ["save_sign_in", "sign_out"])
def test_a_revocation_endpoint_changed_since_the_sign_in_is_never_sent_to(
    tmp_path: Path, call: str
) -> None:
    world = World(tmp_path, oauth_item())
    broker = world.broker(servers(replace(DYNAMIC, revocation_endpoint=ELSEWHERE)))
    if call == "save_sign_in":
        new = new_item(
            bound=bound_values(replace(DYNAMIC, revocation_endpoint=ELSEWHERE), HTTP)
        )
        got = asyncio.run(broker.save_sign_in("notes", new))
    else:
        got = asyncio.run(broker.sign_out("notes"))
    assert got == SignInWritten(ANOTHER_PLACE)
    assert world.endpoint.urls == []


def test_an_old_item_that_cannot_be_read_is_said_to_hold(tmp_path: Path) -> None:
    world = World(tmp_path, None)
    world.secrets.saved[item_name("notes")] = Secret("x", "not an item")
    assert asyncio.run(world.broker(servers()).sign_out("notes")) == SignInWritten(
        "The old sign-in of notes could not be read, so it was not revoked. It"
        " stays valid at its service until it expires."
    )
    assert item_name("notes") not in world.secrets.saved
    assert world.endpoint.urls == []


@pytest.mark.parametrize("kind", ["needs_user", "unavailable"])
def test_an_old_item_whose_read_fails_on_a_sign_in_is_said_to_hold(
    tmp_path: Path, kind: FailureKind
) -> None:
    # A Keychain slow to unlock answers the read late, then takes the save.
    world = World(tmp_path, oauth_item())
    world.secrets.failing_gets = 1
    world.secrets.failing_kind = kind
    assert save(world, new_item()) == SignInWritten(NONE_READ)
    assert saved_refresh(world) == NEW_REFRESH
    assert world.endpoint.urls == []


def test_an_old_item_of_a_file_no_longer_oauth_is_said_to_hold(
    tmp_path: Path,
) -> None:
    world = World(tmp_path, oauth_item())
    broker = world.broker({"notes": ServerSignIn(HTTP, StaticSignIn("static"))})
    assert asyncio.run(broker.sign_out("notes")) == SignInWritten(ANOTHER_PLACE)
    assert world.endpoint.urls == []


@pytest.mark.parametrize("call", ["save_sign_in", "sign_out"])
def test_a_refresh_not_saved_is_the_grant_revoked(tmp_path: Path, call: str) -> None:
    world = World(tmp_path, oauth_item())
    broker = world.broker(alone())

    async def scenario() -> SignInWritten | Failure:
        await broker.token("notes")
        world.clock.wall += timedelta(hours=1)
        world.secrets.failing_puts = 1
        unsaved = await broker.token("notes")
        assert isinstance(unsaved, Failure)
        if call == "save_sign_in":
            return await broker.save_sign_in("notes", new_item())
        return await broker.sign_out("notes")

    assert asyncio.run(scenario()) == SignInWritten(None)
    # The second refresh's token, which only memory held, is the one ended.
    assert world.endpoint.urls[-1] == REVOKE_URL
    assert world.endpoint.forms[-1]["token"] == "made-up-refresh-2"


def test_with_no_revocation_endpoint_the_old_grant_is_said_to_hold(
    tmp_path: Path,
) -> None:
    without = replace(DYNAMIC, revocation_endpoint=None)
    world = World(tmp_path, oauth_item(bound=bound_values(without, HTTP)))
    got = save(world, new_item(bound=bound_values(without, HTTP)), without)
    assert got == SignInWritten(
        "notes names no revocation endpoint, so its old sign-in stays valid there"
        " until it expires."
    )
    assert world.endpoint.urls == []


def test_a_revocation_that_fails_is_said_and_leaves_the_new_sign_in(
    tmp_path: Path,
) -> None:
    world = World(tmp_path, oauth_item())
    world.endpoint.answers = [lambda n: httpx.Response(503)]
    got = save(world, new_item())
    assert got == SignInWritten(
        "The old sign-in of notes was not revoked, so it stays valid there until"
        " it expires: notes did not revoke the old sign-in (503)."
    )
    assert saved_refresh(world) == NEW_REFRESH


def test_a_save_that_fails_revokes_nothing(tmp_path: Path) -> None:
    world = World(tmp_path, oauth_item())
    world.secrets.failing_puts = 1
    got = save(world, new_item())
    assert isinstance(got, Failure) and got.kind == "needs_user"
    assert saved_refresh(world) == FIRST_REFRESH
    assert world.endpoint.urls == []


def test_a_new_sign_in_stands_over_a_token_in_memory_and_an_unsaved_refresh(
    tmp_path: Path,
) -> None:
    world = World(tmp_path, oauth_item())
    broker = world.broker(servers())

    async def scenario() -> list[Secret | Failure]:
        held = await broker.token("notes")
        world.clock.wall += timedelta(hours=1)
        world.secrets.failing_puts = 1
        unsaved = await broker.token("notes")
        await broker.save_sign_in("notes", new_item())
        return [held, unsaved, await broker.token("notes")]

    held, unsaved, after = asyncio.run(scenario())
    assert isinstance(held, Secret) and isinstance(unsaved, Failure)
    assert isinstance(after, Secret) and after.reveal() == "made-up-access-4"
    refreshes = [form for form in world.endpoint.forms if "refresh_token" in form]
    assert refreshes[-1]["refresh_token"] == NEW_REFRESH
    assert saved_refresh(world) == "made-up-refresh-4"


def test_a_new_sign_in_s_token_is_given_in_place_of_the_one_in_memory(
    tmp_path: Path,
) -> None:
    world = World(tmp_path, oauth_item())
    broker = world.broker(servers())
    fresh = new_item(
        access_token=Secret("connector_notes_access", "made-up-access-new"),
        access_expires_at=utc_text(world.later(7_200)),
    )

    async def scenario() -> list[Secret | Failure]:
        held = await broker.token("notes")
        await broker.save_sign_in("notes", fresh)
        return [held, await broker.token("notes")]

    held, after = asyncio.run(scenario())
    assert isinstance(held, Secret) and held.reveal() == "made-up-access-1"
    assert isinstance(after, Secret) and after.reveal() == "made-up-access-new"


def test_a_new_sign_in_s_secrets_reach_the_scan(tmp_path: Path) -> None:
    world = World(tmp_path, None)
    save(world, new_item())
    assert NEW_REFRESH in [secret.reveal() for secret in world.told]


def test_a_stop_while_the_sign_in_saves_still_saves_under_the_locks(
    tmp_path: Path,
) -> None:
    world = World(tmp_path, oauth_item())
    world.secrets.hold = threading.Event()
    broker = world.broker(servers())

    async def scenario() -> None:
        saving = asyncio.create_task(broker.save_sign_in("notes", new_item()))
        while not world.secrets.in_put.is_set():
            await asyncio.sleep(0.01)
        saving.cancel()
        await asyncio.sleep(0.01)
        reading = asyncio.create_task(broker.token("notes"))
        await asyncio.sleep(0.05)
        assert not reading.done() and world.endpoint.urls == []
        assert world.secrets.hold is not None
        world.secrets.hold.set()
        with pytest.raises(asyncio.CancelledError):
            await saving
        await reading

    asyncio.run(scenario())
    assert world.endpoint.forms[-1]["refresh_token"] == NEW_REFRESH


@pytest.mark.parametrize("call", ["save_sign_in", "sign_out"])
def test_a_server_with_no_sign_in_here_is_refused(tmp_path: Path, call: str) -> None:
    world = World(tmp_path, oauth_item())
    broker = world.broker(servers())
    if call == "save_sign_in":
        got = asyncio.run(broker.save_sign_in("calendar", new_item()))
    else:
        got = asyncio.run(broker.sign_out("calendar"))
    assert isinstance(got, Failure) and got.kind == "invalid_input"


def test_an_item_too_long_is_refused_before_anything_is_written(
    tmp_path: Path,
) -> None:
    world = World(tmp_path, oauth_item())
    got = save(world, new_item(client_id="c" * 4_000))
    assert isinstance(got, Failure) and got.kind == "invalid_input"
    assert world.secrets.puts == 0


def test_a_sign_out_removes_the_item_and_revokes_its_grant(tmp_path: Path) -> None:
    world = World(tmp_path, oauth_item())
    got = asyncio.run(world.broker(alone()).sign_out("notes"))
    assert got == SignInWritten(None)
    assert item_name("notes") not in world.secrets.saved
    assert world.endpoint.urls == [REVOKE_URL]
    assert world.endpoint.forms[0]["token"] == FIRST_REFRESH


def test_a_sign_out_of_a_typed_client_revokes_when_no_other_shares_it(
    tmp_path: Path,
) -> None:
    world = World(tmp_path, oauth_item())
    world.store_item("files", oauth_item(client_id="made-up-other-client"))
    assert asyncio.run(world.broker(servers(SIGN_IN)).sign_out("notes")) == (
        SignInWritten(None)
    )
    assert world.endpoint.urls == [REVOKE_URL]
    # RFC 7009 2.1: a confidential client says who it is with its secret.
    assert world.endpoint.forms[0]["client_secret"] == CLIENT_SECRET


def test_a_sign_out_of_a_shared_client_revokes_nothing(tmp_path: Path) -> None:
    world = World(tmp_path, oauth_item())
    world.store_item("files", oauth_item())
    got = asyncio.run(world.broker(servers()).sign_out("notes"))
    assert got == SignInWritten(f"The sign-in of files uses the same client, {KEPT}")
    assert item_name("notes") not in world.secrets.saved
    assert item_name("files") in world.secrets.saved
    assert world.endpoint.urls == []


def test_another_client_does_not_stop_the_revocation(tmp_path: Path) -> None:
    world = World(tmp_path, oauth_item())
    other_secret = Secret("connector_files_client_secret", "made-up-other-secret")
    world.store_item(
        "files",
        oauth_item(client_id="made-up-other-client", client_secret=other_secret),
    )
    assert asyncio.run(world.broker(servers()).sign_out("notes")) == (
        SignInWritten(None)
    )
    assert world.endpoint.urls == [REVOKE_URL]
    # The other item's secrets were read, so the scan knows them.
    assert "made-up-other-secret" in [secret.reveal() for secret in world.told]


def test_another_item_that_cannot_be_read_counts_as_shared(tmp_path: Path) -> None:
    world = World(tmp_path, oauth_item())
    world.secrets.saved[item_name("files")] = Secret("x", "not an item")
    got = asyncio.run(world.broker(servers()).sign_out("notes"))
    assert isinstance(got, SignInWritten) and got.note is not None
    assert world.endpoint.urls == []


@pytest.mark.parametrize("kind", ["unavailable", "needs_user"])
def test_another_item_that_fails_to_read_counts_as_shared(
    tmp_path: Path, kind: FailureKind
) -> None:
    # A locked Keychain, a refused prompt and a missing item are all
    # `needs_user`, so even a missing one is not taken as unshared.
    world = World(tmp_path, oauth_item())
    world.store_item("files", oauth_item())
    world.secrets.unreadable = {item_name("files")}
    world.secrets.failing_kind = kind
    got = asyncio.run(world.broker(servers()).sign_out("notes"))
    assert got == SignInWritten(
        f"No sign-in of files, at the same issuer, could be read, and one may"
        f" share the client, {KEPT}"
    )
    assert world.endpoint.urls == []


def test_a_server_whose_file_does_not_read_counts_as_shared(tmp_path: Path) -> None:
    world = World(tmp_path, oauth_item())
    broker = OAuthBroker(
        alone(),
        world.secrets,
        world.clock,
        httpx.AsyncClient(transport=httpx.MockTransport(world.endpoint)),
        world.lock_folder,
        world.told.append,
        unread_files=["files", "notes"],
    )
    assert asyncio.run(broker.sign_out("notes")) == SignInWritten(
        f"The file of files does not read, so its sign-in may share the client, {KEPT}"
    )
    assert world.endpoint.urls == []


def test_a_server_with_no_file_that_reads_is_signed_out_with_nothing_sent(
    tmp_path: Path,
) -> None:
    world = World(tmp_path, None)
    world.secrets.saved[item_name("gone")] = Secret("x", "an item of a gone file")
    broker = world.broker(alone())
    got = asyncio.run(broker.sign_out_unread("gone"))
    assert got == SignInWritten(
        "No file of gone reads, so no sign-in of it was revoked. If one was"
        " saved, it is removed here but stays valid at its service until it"
        " expires or you remove the app's access there."
    )
    assert item_name("gone") not in world.secrets.saved
    assert world.endpoint.urls == []
    world.secrets.saved[item_name("gone")] = Secret("x", "an item of a gone file")
    world.secrets.failing_removes = 1
    failed = asyncio.run(broker.sign_out_unread("gone"))
    assert isinstance(failed, Failure) and item_name("gone") in world.secrets.saved
    # A server whose file reads is signed out where its grant can be revoked.
    refused = asyncio.run(broker.sign_out_unread("notes"))
    assert isinstance(refused, Failure) and refused.kind == "invalid_input"


def test_a_sign_out_with_no_file_waits_for_the_lock_file(tmp_path: Path) -> None:
    world = World(tmp_path, None)
    world.secrets.saved[item_name("gone")] = Secret("x", "an item of a gone file")
    Path(world.lock_folder).mkdir(parents=True)
    other = os.open(Path(world.lock_folder) / "gone.lock", os.O_RDWR | os.O_CREAT)
    fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
    try:
        got = asyncio.run(
            asyncio.wait_for(world.broker(alone()).sign_out_unread("gone"), 5)
        )
    finally:
        os.close(other)
    assert isinstance(got, Failure) and got.kind == "unavailable"
    assert item_name("gone") in world.secrets.saved


def test_a_server_at_another_issuer_is_never_read_for_sharing(
    tmp_path: Path,
) -> None:
    world = World(tmp_path, oauth_item())
    elsewhere = replace(DYNAMIC, issuer="https://other-auth.example.invalid")
    broker = world.broker(
        {"notes": ServerSignIn(HTTP, DYNAMIC), "files": ServerSignIn(HTTP, elsewhere)}
    )
    world.secrets.unreadable = {item_name("files")}
    assert asyncio.run(broker.sign_out("notes")) == SignInWritten(None)
    assert world.endpoint.urls == [REVOKE_URL]


def test_a_sign_out_with_no_item_sends_nothing(tmp_path: Path) -> None:
    world = World(tmp_path, None)
    assert asyncio.run(world.broker(servers()).sign_out("notes")) == SignInWritten(
        "No saved sign-in of notes could be read before it was removed, so none"
        " was revoked. If one was saved, it stays valid at its service until it"
        " expires."
    )
    assert world.endpoint.urls == []


@pytest.mark.parametrize("call", ["save_sign_in", "sign_out"])
def test_the_revocation_runs_after_both_locks_are_let_go(
    tmp_path: Path, call: str
) -> None:
    world = World(tmp_path, oauth_item())
    broker = world.broker(alone())
    lock_file = Path(world.lock_folder) / "notes.lock"
    free: list[bool] = []

    def lock_is_free(number: int) -> httpx.Response:
        # A second open file takes an flock only when no other holds it.
        other = os.open(lock_file, os.O_RDWR)
        try:
            fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
            free.append(True)
        except BlockingIOError:
            free.append(False)
        finally:
            os.close(other)
        return httpx.Response(200)

    world.endpoint.answers = [lock_is_free]
    if call == "save_sign_in":
        got = asyncio.run(broker.save_sign_in("notes", new_item()))
    else:
        got = asyncio.run(broker.sign_out("notes"))
    assert got == SignInWritten(None)
    assert world.endpoint.urls == [REVOKE_URL] and free == [True]


def test_a_stop_while_the_sign_out_removes_still_removes_under_the_locks(
    tmp_path: Path,
) -> None:
    world = World(tmp_path, oauth_item())
    world.secrets.hold = threading.Event()
    broker = world.broker(alone())

    async def scenario() -> None:
        removing = asyncio.create_task(broker.sign_out("notes"))
        while not world.secrets.in_remove.is_set():
            await asyncio.sleep(0.01)
        removing.cancel()
        await asyncio.sleep(0.01)
        reading = asyncio.create_task(broker.token("notes"))
        await asyncio.sleep(0.05)
        # The token waits for the locks the removal still holds.
        assert not reading.done()
        assert world.secrets.hold is not None
        world.secrets.hold.set()
        with pytest.raises(asyncio.CancelledError):
            await removing
        got = await reading
        assert isinstance(got, Failure) and got.kind == "needs_user"

    asyncio.run(scenario())
    assert item_name("notes") not in world.secrets.saved
    assert world.endpoint.answered == [REVOKE_URL]


def held_elsewhere(world: World) -> int:
    """Hold notes's lock file from another open file, as another process would."""
    Path(world.lock_folder).mkdir(parents=True, exist_ok=True)
    other = os.open(Path(world.lock_folder) / "notes.lock", os.O_RDWR | os.O_CREAT)
    fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
    return other


def test_a_lock_file_held_too_long_lets_go_of_the_lock_here(tmp_path: Path) -> None:
    world = World(tmp_path, oauth_item())
    broker = world.broker(alone())
    other = held_elsewhere(world)

    async def scenario() -> list[SignInWritten | Failure]:
        first = await broker.sign_out("notes")
        os.close(other)
        # Bounded, so a lock still held fails here and does not hang.
        return [first, await asyncio.wait_for(broker.sign_out("notes"), 5)]

    first, second = asyncio.run(scenario())
    assert isinstance(first, Failure) and first.kind == "unavailable"
    assert second == SignInWritten(None)


def test_a_stop_while_the_lock_file_is_awaited_lets_go_of_the_lock_here(
    tmp_path: Path,
) -> None:
    world = World(tmp_path, oauth_item())
    broker = world.broker(alone())
    other = held_elsewhere(world)

    async def scenario() -> SignInWritten | Failure:
        waiting = asyncio.create_task(broker.sign_out("notes"))
        # Each try for the file yields once, and 300 of them give up.
        for _ in range(5):
            await asyncio.sleep(0)
        assert not waiting.done()
        waiting.cancel()
        with pytest.raises(asyncio.CancelledError):
            await waiting
        os.close(other)
        return await asyncio.wait_for(broker.sign_out("notes"), 5)

    assert asyncio.run(scenario()) == SignInWritten(None)
    assert world.endpoint.urls == [REVOKE_URL]


@pytest.mark.parametrize("call", ["save_sign_in", "sign_out"])
def test_a_stop_while_the_old_grant_is_revoked_waits_for_the_answer(
    tmp_path: Path, call: str
) -> None:
    world = World(tmp_path, oauth_item())
    broker = world.broker(alone())

    async def scenario() -> None:
        world.endpoint.gate = asyncio.Event()
        if call == "save_sign_in":
            writing = asyncio.create_task(broker.save_sign_in("notes", new_item()))
        else:
            writing = asyncio.create_task(broker.sign_out("notes"))
        await world.endpoint.started.wait()
        writing.cancel()
        await asyncio.sleep(0.01)
        assert world.endpoint.answered == []
        world.endpoint.gate.set()
        with pytest.raises(asyncio.CancelledError):
            await writing

    asyncio.run(scenario())
    assert world.endpoint.answered == [REVOKE_URL]


def test_a_sign_out_that_cannot_remove_revokes_nothing(tmp_path: Path) -> None:
    world = World(tmp_path, oauth_item())
    world.secrets.failing_removes = 1
    got = asyncio.run(world.broker(servers()).sign_out("notes"))
    assert isinstance(got, Failure)
    assert item_name("notes") in world.secrets.saved
    assert world.endpoint.urls == []


def test_a_sign_out_ends_the_token_in_memory(tmp_path: Path) -> None:
    world = World(tmp_path, oauth_item())
    broker = world.broker(alone())

    async def scenario() -> Secret | Failure:
        await broker.token("notes")
        await broker.sign_out("notes")
        return await broker.token("notes")

    got = asyncio.run(scenario())
    assert isinstance(got, Failure) and got.kind == "needs_user"
    assert world.endpoint.urls == [TOKEN_URL, REVOKE_URL]


def test_a_known_client_is_only_one_of_a_sign_in_made_for_this_file(
    tmp_path: Path,
) -> None:
    world = World(tmp_path, oauth_item())
    broker = world.broker(servers())
    client = asyncio.run(broker.known_client("notes"))
    assert client is not None and client.client_id == "made-up-client"
    assert client.secret is not None and client.secret.reveal() == CLIENT_SECRET
    world.store_item(
        "notes", oauth_item(bound={**oauth_item().bound, "issuer": "https://x.invalid"})
    )
    assert asyncio.run(broker.known_client("notes")) is None
    world.store_item("notes", static_item())
    assert asyncio.run(broker.known_client("notes")) is None
    world.store_item("notes", None)
    assert asyncio.run(broker.known_client("notes")) is None
    assert asyncio.run(broker.known_client("calendar")) is None


def test_a_typed_client_is_given_to_another_server_only_when_you_choose_it(
    tmp_path: Path,
) -> None:
    world = World(tmp_path, oauth_item())
    # Notes is signed in and files, at the same issuer, is not.
    broker = world.broker(servers(SIGN_IN))
    assert asyncio.run(broker.known_client("files")) is None
    client = asyncio.run(broker.known_client("files", "notes"))
    assert client is not None and client.client_id == "made-up-client"
    # A client registered for one server is that server's alone.
    dynamic = world.broker(servers(DYNAMIC))
    assert asyncio.run(dynamic.known_client("files", "notes")) is None
    assert asyncio.run(broker.known_client("files", "nobody")) is None


def test_a_server_s_own_client_goes_before_the_one_you_chose(tmp_path: Path) -> None:
    world = World(tmp_path, oauth_item())
    both = servers(SIGN_IN)
    record = both["files"]
    world.store_item(
        "files",
        oauth_item(
            client_id="made-up-own-client",
            bound=bound_values(record.sign_in, record.transport),
        ),
    )
    client = asyncio.run(world.broker(both).known_client("files", "notes"))
    assert client is not None and client.client_id == "made-up-own-client"


@pytest.mark.parametrize(
    "changed",
    [
        {"issuer": "https://x.invalid"},
        {"token_endpoint": "https://x.invalid/token"},
        {"client_secret": False},
        {"client": "dynamic"},
    ],
    ids=["issuer", "token endpoint", "no secret", "dynamic"],
)
def test_a_typed_client_is_never_given_to_a_server_of_another_kind(
    tmp_path: Path, changed: dict[str, Any]
) -> None:
    world = World(tmp_path, oauth_item())
    both = servers(SIGN_IN)
    both["files"] = ServerSignIn(HTTP, replace(SIGN_IN, **changed))
    assert asyncio.run(world.broker(both).known_client("files", "notes")) is None


def test_a_client_registered_for_one_server_is_not_typed_for_another(
    tmp_path: Path,
) -> None:
    world = World(tmp_path, oauth_item())
    both = servers(SIGN_IN)
    both["notes"] = ServerSignIn(HTTP, replace(SIGN_IN, client="dynamic"))
    assert asyncio.run(world.broker(both).known_client("files", "notes")) is None


def test_a_saved_sign_in_is_read_with_nothing_sent(tmp_path: Path) -> None:
    ends = utc_text(START + timedelta(days=30))
    world = World(tmp_path, oauth_item(refresh_expires_at=ends))
    broker = world.broker(servers())
    assert asyncio.run(broker.saved_sign_in("notes")) == SavedSignIn(
        SINCE, datetime.fromisoformat(ends), None
    )
    world.store_item("notes", oauth_item())
    assert asyncio.run(broker.saved_sign_in("notes")) == SavedSignIn(SINCE, None, None)
    world.store_item("notes", None)
    missing = asyncio.run(broker.saved_sign_in("notes"))
    assert isinstance(missing, Failure) and missing.kind == "needs_user"
    assert world.endpoint.urls == []


def test_a_typed_token_s_end_is_the_end_of_its_day_in_utc(tmp_path: Path) -> None:
    world = World(tmp_path, None)
    world.store_item("files", static_item("2026-11-26"))
    broker = world.broker({"files": ServerSignIn(LOCAL, StaticSignIn("static"))})
    assert asyncio.run(broker.saved_sign_in("files")) == SavedSignIn(
        SINCE, datetime(2026, 11, 27, tzinfo=UTC), None
    )
