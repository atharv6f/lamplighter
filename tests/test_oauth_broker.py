"""The OAuth broker over a made-up token endpoint, a store in memory, a fake clock."""

import asyncio
import os
import threading
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path

import httpx
import pytest

from lamplighter.adapters.broker import ServerSignIn
from lamplighter.adapters.broker.item import OAuthItem, decoded, item_name
from lamplighter.ports import (
    Failure,
    FailureKind,
    FreshnessReport,
    NoSignIn,
    Secret,
    StaticSignIn,
    utc_text,
)
from tests.broker_world import (
    CLIENT_SECRET,
    FIRST_REFRESH,
    HTTP,
    LOCAL,
    SIGN_IN,
    STATIC_TOKEN,
    TOKEN_URL,
    StandingClock,
    World,
    granted,
    oauth_item,
    static_item,
)
from tests.fake_clock import START

MADE_UP = (
    CLIENT_SECRET,
    FIRST_REFRESH,
    STATIC_TOKEN,
    "made-up-access",
    "made-up-refresh",
)


def value(got: Secret | Failure) -> str:
    assert isinstance(got, Secret), got
    return got.reveal()


def saved(world: World, server: str = "notes") -> object:
    return decoded(server, world.secrets.saved[item_name(server)])


def no_secret_in(failure: Failure | FreshnessReport) -> None:
    for piece in MADE_UP:
        assert piece not in repr(failure)


def test_a_refresh_sends_the_saved_sign_in_to_the_pinned_endpoint(
    tmp_path: Path,
) -> None:
    world = World(tmp_path, oauth_item())
    got = asyncio.run(world.broker().token("notes"))
    assert value(got) == "made-up-access-1"
    assert world.endpoint.urls == [TOKEN_URL]
    assert world.endpoint.forms == [
        {
            "grant_type": "refresh_token",
            "refresh_token": FIRST_REFRESH,
            "client_id": "made-up-client",
            "resource": SIGN_IN.resource,
            "client_secret": CLIENT_SECRET,
        }
    ]


def test_the_new_tokens_are_saved_before_either_is_used(tmp_path: Path) -> None:
    world = World(tmp_path, oauth_item())
    asyncio.run(world.broker().token("notes"))
    item = saved(world)
    assert isinstance(item, OAuthItem)
    assert item.refresh_token.reveal() == "made-up-refresh-1"
    assert item.access_token is not None
    assert item.access_token.reveal() == "made-up-access-1"
    assert item.access_expires_at == utc_text(START + timedelta(hours=1))
    assert world.secrets.puts == 1


def test_a_service_that_keeps_its_refresh_token_keeps_the_old_one(
    tmp_path: Path,
) -> None:
    world = World(tmp_path, oauth_item())
    world.endpoint.answers = [lambda n: granted(n, refresh_token=None)]
    asyncio.run(world.broker().token("notes"))
    item = saved(world)
    assert isinstance(item, OAuthItem)
    assert item.refresh_token.reveal() == FIRST_REFRESH


def test_a_rotated_refresh_token_is_the_one_the_next_refresh_sends(
    tmp_path: Path,
) -> None:
    world = World(tmp_path, oauth_item())
    broker = world.broker()

    async def scenario() -> None:
        await broker.token("notes")
        world.clock.wall += timedelta(hours=2)
        await broker.token("notes")

    asyncio.run(scenario())
    assert [form["refresh_token"] for form in world.endpoint.forms] == [
        FIRST_REFRESH,
        "made-up-refresh-1",
    ]


def test_a_token_in_memory_is_given_with_no_read_until_its_last_minute(
    tmp_path: Path,
) -> None:
    world = World(tmp_path, oauth_item())
    broker = world.broker()

    async def scenario() -> list[str]:
        given = [value(await broker.token("notes"))]
        world.secrets.saved.clear()
        world.clock.wall += timedelta(minutes=58)
        given.append(value(await broker.token("notes")))
        world.clock.wall += timedelta(minutes=1, seconds=1)
        got = await broker.token("notes")
        assert isinstance(got, Failure) and got.kind == "needs_user"
        return given

    assert asyncio.run(scenario()) == ["made-up-access-1"] * 2


def test_two_callers_at_once_make_one_refresh(tmp_path: Path) -> None:
    world = World(tmp_path, oauth_item())
    broker = world.broker()

    async def scenario() -> list[Secret | Failure]:
        return list(await asyncio.gather(broker.token("notes"), broker.token("notes")))

    got = asyncio.run(scenario())
    assert [value(each) for each in got] == ["made-up-access-1"] * 2
    assert len(world.endpoint.forms) == 1
    # The second caller waited on the lock in this process, so it never
    # polled the file's.
    assert world.clock.slept == []


def test_a_second_process_uses_the_first_s_saved_token(tmp_path: Path) -> None:
    world = World(tmp_path, oauth_item())
    world.clock = StandingClock()

    async def scenario() -> list[Secret | Failure]:
        one, two = world.broker(), world.broker()
        return list(await asyncio.gather(one.token("notes"), two.token("notes")))

    got = world.run(scenario())
    assert [value(each) for each in got] == ["made-up-access-1"] * 2
    assert len(world.endpoint.forms) == 1


def test_a_renew_of_an_old_token_gives_the_newer_one_with_one_refresh(
    tmp_path: Path,
) -> None:
    world = World(tmp_path, oauth_item())
    broker = world.broker()

    async def scenario() -> list[str]:
        first = await broker.token("notes")
        assert isinstance(first, Secret)
        one, two = await asyncio.gather(
            broker.renew("notes", first), broker.renew("notes", first)
        )
        return [value(one), value(two)]

    assert asyncio.run(scenario()) == ["made-up-access-2"] * 2
    assert len(world.endpoint.forms) == 2


@pytest.mark.parametrize("status", [400, 401])
@pytest.mark.parametrize(
    "error", ["invalid_grant", "invalid_client", "unauthorized_client"]
)
def test_a_grant_turned_down_needs_you_and_leaves_the_item(
    tmp_path: Path, error: str, status: int
) -> None:
    world = World(tmp_path, oauth_item())
    before = world.secrets.saved[item_name("notes")]
    world.endpoint.answers = [lambda n: httpx.Response(status, json={"error": error})]
    got = asyncio.run(world.broker().token("notes"))
    assert isinstance(got, Failure) and got.kind == "needs_user"
    assert got.message == (
        f"notes turned down the saved sign-in ({error}). Sign in again in the"
        " app, under Connections, or with lamplighter connectors sign-in notes."
    )
    assert world.secrets.saved[item_name("notes")] is before
    no_secret_in(got)


@pytest.mark.parametrize(
    ("answer", "kind"),
    [
        (
            httpx.Response(500, text="made-up-refresh-0 made-up-client-secret"),
            "unavailable",
        ),
        (httpx.Response(429), "throttled"),
        (httpx.Response(400, json={"error": "invalid_request"}), "unavailable"),
        (
            httpx.Response(302, headers={"Location": "https://elsewhere.invalid/"}),
            "unavailable",
        ),
        (httpx.Response(200, json={"token_type": "Bearer"}), "unavailable"),
        (
            httpx.Response(
                200, json={"access_token": "made-up-access-x", "token_type": "mac"}
            ),
            "unavailable",
        ),
        (
            httpx.Response(
                200, json={"access_token": "made-up-access-x", "expires_in": True}
            ),
            "unavailable",
        ),
        (httpx.Response(200, text="not json"), "unavailable"),
        (httpx.Response(200, content=b"[" * 200_000), "unavailable"),
        (
            httpx.Response(
                200, json={"access_token": "made-up-access-x", "expires_in": 10**12}
            ),
            "unavailable",
        ),
        (
            httpx.Response(
                200,
                json={
                    "access_token": "made-up-access-x",
                    "refresh_token_expires_in": 10**12,
                },
            ),
            "unavailable",
        ),
        (
            httpx.Response(
                200, json={"access_token": "made-up-access-x", "refresh_token": 7}
            ),
            "unavailable",
        ),
        (
            httpx.Response(
                200,
                json={
                    "access_token": "made-up-access-x",
                    "refresh_token_expires_in": "soon",
                },
            ),
            "unavailable",
        ),
    ],
    ids=[
        "500",
        "429",
        "another error",
        "a redirect",
        "no token",
        "not bearer",
        "bool life",
        "not json",
        "json too deep",
        "life past any date",
        "refresh life past any date",
        "refresh token not text",
        "refresh life not seconds",
    ],
)
def test_any_other_answer_leaves_the_item_and_says_nothing_of_it(
    tmp_path: Path, answer: httpx.Response, kind: str
) -> None:
    world = World(tmp_path, oauth_item())
    before = world.secrets.saved[item_name("notes")]
    world.endpoint.answers = [lambda n: answer]
    got = asyncio.run(world.broker().token("notes"))
    assert isinstance(got, Failure) and got.kind == kind, got
    assert world.secrets.saved[item_name("notes")] is before
    assert len(world.endpoint.urls) == 1
    no_secret_in(got)


def test_an_answer_with_no_type_or_life_is_a_bearer_token_for_an_hour(
    tmp_path: Path,
) -> None:
    world = World(tmp_path, oauth_item())
    world.endpoint.answers = [
        lambda n: httpx.Response(200, json={"access_token": "made-up-access-x"}),
        lambda n: httpx.Response(
            200, json={"access_token": "made-up-access-y", "token_type": "bEaReR"}
        ),
    ]
    broker = world.broker()

    async def scenario() -> list[Secret | Failure]:
        first = await broker.token("notes")
        world.clock.wall += timedelta(seconds=3_600 - 61)
        held = await broker.token("notes")
        world.clock.wall += timedelta(seconds=2)
        return [first, held, await broker.token("notes")]

    first, held, renewed = asyncio.run(scenario())
    assert value(first) == value(held) == "made-up-access-x"
    assert value(renewed) == "made-up-access-y"
    assert len(world.endpoint.forms) == 2


def test_a_token_endpoint_out_of_reach_says_only_that(tmp_path: Path) -> None:
    world = World(tmp_path, oauth_item())

    def unreachable(number: int) -> httpx.Response:
        sent = world.endpoint.forms[-1]
        raise httpx.ConnectError(f"made-up failure sending {sent}")

    world.endpoint.answers = [unreachable]
    got = asyncio.run(world.broker().token("notes"))
    assert isinstance(got, Failure) and got.kind == "unavailable"
    assert got.message == "notes's token endpoint could not be reached."
    no_secret_in(got)


def test_an_answer_over_a_mebibyte_is_not_read(tmp_path: Path) -> None:
    world = World(tmp_path, oauth_item())
    world.endpoint.answers = [lambda n: httpx.Response(200, content=b" " * 1_048_577)]
    got = asyncio.run(world.broker().token("notes"))
    assert isinstance(got, Failure) and got.message.endswith("an answer over 1 MiB.")


def test_a_failed_put_keeps_the_tokens_and_the_next_call_saves_them(
    tmp_path: Path,
) -> None:
    world = World(tmp_path, oauth_item())
    world.secrets.failing_puts = 1
    broker = world.broker()

    async def scenario() -> tuple[Secret | Failure, Secret | Failure]:
        return await broker.token("notes"), await broker.token("notes")

    first, second = asyncio.run(scenario())
    assert isinstance(first, Failure) and first.kind == "unavailable"
    assert first.message == (
        "The new sign-in of notes could not be saved: The made-up store is locked."
    )
    assert value(second) == "made-up-access-1"
    assert len(world.endpoint.forms) == 1
    item = saved(world)
    assert isinstance(item, OAuthItem)
    assert item.refresh_token.reveal() == "made-up-refresh-1"


def test_an_unsaved_refresh_is_dropped_when_another_wrote_since(
    tmp_path: Path,
) -> None:
    world = World(tmp_path, oauth_item())
    world.secrets.failing_puts = 1
    broker = world.broker()
    newer = oauth_item(
        refresh_token=Secret("connector_notes_refresh", "made-up-refresh-new")
    )

    async def scenario() -> Secret | Failure:
        await broker.token("notes")
        # A sign-in in another process wrote its own item since.
        world.store_item("notes", newer)
        return await broker.token("notes")

    got = asyncio.run(scenario())
    assert value(got) == "made-up-access-2"
    assert world.endpoint.forms[-1]["refresh_token"] == "made-up-refresh-new"


def test_an_unsaved_refresh_is_never_saved_after_a_sign_out(tmp_path: Path) -> None:
    world = World(tmp_path, oauth_item())
    world.secrets.failing_puts = 1
    broker = world.broker()

    async def scenario() -> Secret | Failure:
        await broker.token("notes")
        world.store_item("notes", None)
        return await broker.token("notes")

    got = asyncio.run(scenario())
    assert isinstance(got, Failure) and got.kind == "needs_user"
    assert item_name("notes") not in world.secrets.saved


def test_a_sign_in_that_can_not_be_read_now_is_not_a_missing_one(
    tmp_path: Path,
) -> None:
    world = World(tmp_path, oauth_item())
    world.secrets.unreadable = {item_name("notes")}
    got = asyncio.run(world.broker().signed_in_at("notes"))
    assert isinstance(got, Failure) and got.kind == "unavailable"


@pytest.mark.parametrize("kind", ["needs_user", "unavailable"])
def test_an_unsaved_refresh_is_kept_through_a_read_that_fails(
    tmp_path: Path, kind: FailureKind
) -> None:
    world = World(tmp_path, oauth_item())
    world.secrets.failing_kind = kind
    world.secrets.failing_puts = 1
    broker = world.broker()

    async def scenario() -> list[Secret | Failure]:
        first = await broker.token("notes")
        # The Keychain is still locked at the next call.
        world.secrets.failing_gets = 1
        return [first, await broker.token("notes"), await broker.token("notes")]

    first, locked, unlocked = asyncio.run(scenario())
    assert isinstance(first, Failure) and isinstance(locked, Failure)
    # No new sign-in would open it, so it is never said to need one.
    assert locked.kind == "unavailable"
    assert value(unlocked) == "made-up-access-1"
    assert len(world.endpoint.forms) == 1
    item = saved(world)
    assert isinstance(item, OAuthItem)
    assert item.refresh_token.reveal() == "made-up-refresh-1"


def test_an_unsaved_refresh_whose_second_save_fails_is_kept_for_the_next(
    tmp_path: Path,
) -> None:
    world = World(tmp_path, oauth_item())
    world.secrets.failing_puts = 2
    broker = world.broker()

    async def scenario() -> list[Secret | Failure]:
        return [await broker.token("notes") for _ in range(3)]

    first, second, third = asyncio.run(scenario())
    assert isinstance(first, Failure)
    assert isinstance(second, Failure) and second.kind == "unavailable"
    assert second.message == (
        "The new sign-in of notes could not be saved: The made-up store is locked."
    )
    assert value(third) == "made-up-access-1"
    assert len(world.endpoint.forms) == 1


def test_a_stop_while_an_unsaved_refresh_is_saved_again_keeps_it(
    tmp_path: Path,
) -> None:
    world = World(tmp_path, oauth_item())
    world.secrets.failing_puts = 2
    broker = world.broker()

    async def scenario() -> Secret | Failure:
        await broker.token("notes")
        world.secrets.hold = threading.Event()
        asked = asyncio.create_task(broker.token("notes"))
        while not world.secrets.in_put.is_set():
            await asyncio.sleep(0.01)
        asked.cancel()
        await asyncio.sleep(0.01)
        # The locks are held while the save may still land, so no other
        # caller reads the old item and saves over it.
        waiting = asyncio.create_task(broker.token("notes"))
        await asyncio.sleep(0.05)
        assert not waiting.done() and world.secrets.puts == 2
        world.secrets.hold.set()
        with pytest.raises(asyncio.CancelledError):
            await asked
        world.secrets.hold = None
        return await waiting

    got = asyncio.run(scenario())
    assert value(got) == "made-up-access-1"
    assert len(world.endpoint.forms) == 1


def test_a_refresh_cut_by_a_stop_while_the_answer_comes_is_still_saved(
    tmp_path: Path,
) -> None:
    world = World(tmp_path, oauth_item())
    world.endpoint.gate = asyncio.Event()
    broker = world.broker()

    async def scenario() -> None:
        asked = asyncio.create_task(broker.token("notes"))
        await world.endpoint.started.wait()
        asked.cancel()
        await asyncio.sleep(0)
        assert world.endpoint.gate is not None
        world.endpoint.gate.set()
        with pytest.raises(asyncio.CancelledError):
            await asked

    asyncio.run(scenario())
    item = saved(world)
    assert isinstance(item, OAuthItem)
    assert item.refresh_token.reveal() == "made-up-refresh-1"


def test_a_refresh_cut_by_a_stop_while_it_saves_is_still_saved(
    tmp_path: Path,
) -> None:
    world = World(tmp_path, oauth_item())
    world.secrets.hold = threading.Event()
    broker = world.broker()

    async def scenario() -> None:
        asked = asyncio.create_task(broker.token("notes"))
        while not world.secrets.in_put.is_set():
            await asyncio.sleep(0.01)
        asked.cancel()
        await asyncio.sleep(0.01)
        assert world.secrets.hold is not None
        world.secrets.hold.set()
        with pytest.raises(asyncio.CancelledError):
            await asked

    asyncio.run(scenario())
    item = saved(world)
    assert isinstance(item, OAuthItem)
    assert item.refresh_token.reveal() == "made-up-refresh-1"


@pytest.mark.parametrize(
    ("changed", "what"),
    [
        ({"token_endpoint": "https://elsewhere.invalid/token"}, "token endpoint"),
        ({"issuer": "https://elsewhere.invalid"}, "issuer"),
        ({"resource": "https://elsewhere.invalid/mcp"}, "resource"),
        ({"url": "https://elsewhere.invalid/mcp"}, "address"),
    ],
)
def test_an_item_made_for_another_place_is_never_sent(
    tmp_path: Path, changed: dict[str, str], what: str
) -> None:
    world = World(tmp_path, oauth_item())
    item = oauth_item()
    world.store_item("notes", oauth_item(bound={**item.bound, **changed}))
    got = asyncio.run(world.broker().token("notes"))
    assert isinstance(got, Failure) and got.kind == "needs_user"
    assert got.message == (
        f"The saved sign-in of notes was made for another {what}. Sign in again in the"
        " app, under Connections, or with lamplighter connectors sign-in notes."
    )
    assert world.endpoint.urls == []
    assert world.told == []


def test_a_damaged_item_needs_you_and_sends_nothing(tmp_path: Path) -> None:
    world = World(tmp_path, None)
    world.secrets.saved[item_name("notes")] = Secret("connector_notes", "eyJub3Q")
    got = asyncio.run(world.broker().token("notes"))
    assert isinstance(got, Failure) and got.kind == "needs_user"
    assert "cannot be read" in got.message
    assert world.endpoint.urls == []


def test_every_secret_the_broker_holds_reaches_the_scan(tmp_path: Path) -> None:
    world = World(tmp_path, oauth_item())
    asyncio.run(world.broker().token("notes"))
    told = {secret.reveal() for secret in world.told}
    assert {
        CLIENT_SECRET,
        FIRST_REFRESH,
        "made-up-access-1",
        "made-up-refresh-1",
    } <= told


def files_world(tmp_path: Path, expires_on: str | None) -> tuple[World, ServerSignIn]:
    world = World(tmp_path, None)
    world.store_item("files", static_item(expires_on))
    return world, ServerSignIn(LOCAL, StaticSignIn("static"))


def test_an_oauth_item_for_a_server_whose_file_now_says_static_needs_you(
    tmp_path: Path,
) -> None:
    world = World(tmp_path, oauth_item())
    record = ServerSignIn(HTTP, StaticSignIn("static"))
    got = asyncio.run(world.broker({"notes": record}).token("notes"))
    assert isinstance(got, Failure) and got.kind == "needs_user"
    assert world.endpoint.urls == []


@pytest.mark.parametrize("expires_on", [None, "2026-11-26"])
def test_a_static_token_is_given_through_its_day(
    tmp_path: Path, expires_on: str | None
) -> None:
    world, record = files_world(tmp_path, expires_on)
    got = asyncio.run(world.broker({"files": record}).token("files"))
    assert value(got) == STATIC_TOKEN
    assert world.endpoint.urls == []


def test_a_static_token_past_its_day_needs_you(tmp_path: Path) -> None:
    world, record = files_world(tmp_path, "2026-11-25")
    got = asyncio.run(world.broker({"files": record}).token("files"))
    assert isinstance(got, Failure) and got.kind == "needs_user"
    assert got.message == (
        "The token of files expired on 2026-11-25. Sign in again in the"
        " app, under Connections, or with lamplighter connectors sign-in files."
    )
    no_secret_in(got)


@pytest.mark.parametrize("named", ["calendar", "open"])
def test_a_server_with_no_sign_in_here_is_refused(tmp_path: Path, named: str) -> None:
    world = World(tmp_path, oauth_item())
    open_server = ServerSignIn(HTTP, NoSignIn("none"))
    got = asyncio.run(world.broker({"open": open_server}).token(named))
    assert isinstance(got, Failure) and got.kind == "invalid_input"


def test_a_lock_another_process_holds_for_30_seconds_is_unavailable(
    tmp_path: Path,
) -> None:
    import fcntl

    world = World(tmp_path, oauth_item())
    os.makedirs(world.lock_folder)
    held = os.open(Path(world.lock_folder) / "notes.lock", os.O_RDWR | os.O_CREAT)
    fcntl.flock(held, fcntl.LOCK_EX)
    try:
        got = asyncio.run(world.broker().token("notes"))
    finally:
        os.close(held)
    assert isinstance(got, Failure) and got.kind == "unavailable"
    assert got.message == "Another Lamplighter process is signing in to notes."
    assert sum(world.clock.slept) == pytest.approx(30, abs=0.2)
    assert world.endpoint.urls == []


def test_a_lock_given_up_on_leaves_no_file_open(tmp_path: Path) -> None:
    import fcntl

    world = World(tmp_path, oauth_item())
    os.makedirs(world.lock_folder)
    held = os.open(Path(world.lock_folder) / "notes.lock", os.O_RDWR | os.O_CREAT)
    fcntl.flock(held, fcntl.LOCK_EX)
    try:
        before = len(os.listdir("/dev/fd"))
        asyncio.run(world.broker().token("notes"))
        assert len(os.listdir("/dev/fd")) == before
    finally:
        os.close(held)


def test_the_lock_file_is_the_user_s_alone(tmp_path: Path) -> None:
    world = World(tmp_path, oauth_item())
    asyncio.run(world.broker().token("notes"))
    lock = Path(world.lock_folder) / "notes.lock"
    assert lock.stat().st_mode & 0o777 == 0o600
    assert Path(world.lock_folder).stat().st_mode & 0o777 == 0o700


def fresh_report(
    world: World, server: str = "notes", record: ServerSignIn | None = None
) -> FreshnessReport:
    broker = world.broker(None if record is None else {server: record})
    got = asyncio.run(broker.ensure_fresh(server, world.later(86_400)))
    no_secret_in(got)
    return got


def test_a_token_that_lasts_past_the_time_asked_is_fresh(tmp_path: Path) -> None:
    lasting = utc_text(START + timedelta(hours=48))
    access = Secret("connector_notes_access", "made-up-access-kept")
    world = World(tmp_path, oauth_item(access_token=access, access_expires_at=lasting))
    assert fresh_report(world).state == "fresh"
    assert world.endpoint.urls == []


def test_a_refresh_that_works_says_refreshed(tmp_path: Path) -> None:
    world = World(tmp_path, oauth_item())
    got = fresh_report(world)
    assert (got.state, got.until, got.message) == (
        "refreshed",
        None,
        "notes was refreshed.",
    )
    assert len(world.endpoint.urls) == 1


def test_a_refresh_token_that_ends_within_a_week_after_says_so(tmp_path: Path) -> None:
    world = World(tmp_path, oauth_item())
    three_days = 3 * 86_400
    world.endpoint.answers = [lambda n: granted(n, refresh_token_expires_in=three_days)]
    got = fresh_report(world)
    # Saved times keep whole milliseconds.
    ends = datetime.fromisoformat(utc_text(START + timedelta(seconds=three_days)))
    assert (got.state, got.until) == ("expires_soon", ends)
    assert got.message == "The sign-in of notes ends on 2026-11-29."


def test_a_refresh_token_that_ends_before_the_time_asked_needs_you(
    tmp_path: Path,
) -> None:
    world = World(tmp_path, oauth_item())
    world.endpoint.answers = [lambda n: granted(n, refresh_token_expires_in=3_600 * 2)]
    got = fresh_report(world)
    assert got.state == "needs_user"
    assert got.message == (
        "The sign-in of notes ends on 2026-11-26, before it is needed. Sign in"
        " again in the app, under Connections, or with"
        " lamplighter connectors sign-in notes."
    )


@pytest.mark.parametrize(
    ("expires_on", "state"),
    [
        (None, "fresh"),
        ("2026-12-30", "fresh"),
        ("2026-11-30", "expires_soon"),
        ("2026-11-26", "needs_user"),
    ],
)
def test_a_static_token_s_day_decides_its_state(
    tmp_path: Path, expires_on: str | None, state: str
) -> None:
    world, record = files_world(tmp_path, expires_on)
    assert fresh_report(world, "files", record).state == state


def test_no_item_needs_you(tmp_path: Path) -> None:
    world = World(tmp_path, None)
    got = fresh_report(world)
    assert got.state == "needs_user"
    assert "lamplighter connectors sign-in notes" in got.message


def test_a_service_out_of_reach_is_unavailable(tmp_path: Path) -> None:
    world = World(tmp_path, oauth_item())
    world.endpoint.answers = [lambda n: httpx.Response(503)]
    assert fresh_report(world).state == "unavailable"


def test_a_static_token_turned_down_needs_you(tmp_path: Path) -> None:
    world, record = files_world(tmp_path, None)
    broker = world.broker({"files": record})

    async def scenario() -> Secret | Failure:
        refused = await broker.token("files")
        assert isinstance(refused, Secret)
        return await broker.renew("files", refused)

    got = asyncio.run(scenario())
    assert isinstance(got, Failure) and got.kind == "needs_user"
    assert got.message == (
        "files turned down the token you typed. Sign in again in the"
        " app, under Connections, or with lamplighter connectors sign-in files."
    )


def test_a_static_token_in_memory_ends_with_its_day(tmp_path: Path) -> None:
    world, record = files_world(tmp_path, "2026-11-26")
    broker = world.broker({"files": record})

    async def scenario() -> Secret | Failure:
        await broker.token("files")
        world.clock.wall += timedelta(days=1)
        return await broker.token("files")

    got = asyncio.run(scenario())
    assert isinstance(got, Failure) and got.kind == "needs_user"


@pytest.mark.parametrize(
    "changed",
    [
        {"token_endpoint": "https://elsewhere.invalid/token"},
        {"issuer": "https://elsewhere.invalid"},
        {"resource": "https://elsewhere.invalid/mcp"},
    ],
)
def test_a_file_edited_to_another_place_never_gets_the_saved_sign_in(
    tmp_path: Path, changed: dict[str, str]
) -> None:
    world = World(tmp_path, oauth_item())
    moved = ServerSignIn(HTTP, replace(SIGN_IN, **changed))
    got = asyncio.run(world.broker({"notes": moved}).token("notes"))
    assert isinstance(got, Failure) and got.kind == "needs_user"
    assert world.endpoint.urls == []
