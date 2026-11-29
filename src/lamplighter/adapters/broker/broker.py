"""The sign-ins of connector servers, kept in the Keychain, refreshed under a lock."""

import asyncio
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, time, timedelta

import httpx

from lamplighter.adapters.broker.file_lock import release_file_lock, take_file_lock
from lamplighter.adapters.broker.item import (
    Item,
    OAuthItem,
    StaticItem,
    binding_refusal,
    bound_values,
    decoded,
    encoded,
    fingerprint,
    item_name,
)
from lamplighter.adapters.broker.token_requests import Refreshed, refresh
from lamplighter.ports import (
    Clock,
    Failure,
    FailureKind,
    FreshnessReport,
    OAuthSignIn,
    Secret,
    SecretStore,
    ServerTransport,
    SignIn,
    utc_text,
)

_SOURCE = "CredentialBroker/oauth"
# A token with less left than this is refreshed first, so a call never
# starts with a token that runs out on its way.
_MARGIN = timedelta(seconds=60)
# A sign-in that ends this soon after the time asked is named in time.
_SOON = timedelta(days=7)


@dataclass(frozen=True, slots=True)
class ServerSignIn:
    """What the broker knows of one server: how it is reached and how you sign in."""

    transport: ServerTransport
    sign_in: SignIn


@dataclass(frozen=True, slots=True)
class _Held:
    """A token in memory, with its fingerprint, its end and the sign-in's own end."""

    token: Secret
    token_fp: str
    runs_out: datetime | None
    sign_in_ends: datetime | None


@dataclass(frozen=True, slots=True)
class _Unsaved:
    """A refresh's new item that could not be saved, and the item it began from."""

    value: Secret
    began_from: str


@dataclass(frozen=True, slots=True)
class _Given:
    """A token given under the locks, and whether a refresh made it just now."""

    held: _Held
    refreshed: bool


class OAuthBroker:
    """Gives each server's token from its Keychain item. Satisfies CredentialBroker.

    `on_new_secret` is told of every secret the broker reads from an item
    or gets from a refresh, so the scan knows each one the moment the
    broker holds it.
    """

    def __init__(
        self,
        servers: Mapping[str, ServerSignIn],
        secrets: SecretStore,
        clock: Clock,
        http: httpx.AsyncClient,
        lock_folder: str,
        on_new_secret: Callable[[Secret], None],
    ) -> None:
        """Hold the servers by name, and the parts a refresh uses."""
        self._servers = dict(servers)
        self._secrets = secrets
        self._clock = clock
        self._http = http
        self._lock_folder = lock_folder
        self._on_new_secret = on_new_secret
        self._held: dict[str, _Held] = {}
        self._unsaved: dict[str, _Unsaved] = {}
        self._locks = {server: asyncio.Lock() for server in self._servers}

    async def token(self, server: str) -> Secret | Failure:
        """Give a token good for 60 seconds more, refreshing first when needed."""
        held = self._held.get(server)
        if held is not None and _lasts(held, self._clock.now() + _MARGIN):
            return held.token
        given = await self._locked(server, self._clock.now() + _MARGIN, None)
        return given if isinstance(given, Failure) else given.held.token

    async def renew(self, server: str, refused: Secret) -> Secret | Failure:
        """Give a token other than `refused`, refreshing unless another caller did."""
        given = await self._locked(
            server, self._clock.now() + _MARGIN, fingerprint(refused)
        )
        return given if isinstance(given, Failure) else given.held.token

    async def ensure_fresh(
        self, server: str, needed_until: datetime
    ) -> FreshnessReport:
        """Say whether the sign-in holds until `needed_until`, refreshing to show it."""
        given = await self._locked(server, needed_until, None)
        if isinstance(given, Failure):
            state = "needs_user" if given.kind == "needs_user" else "unavailable"
            return FreshnessReport(state, None, given.message)
        ends = given.held.sign_in_ends
        if ends is not None and ends < needed_until:
            return FreshnessReport(
                "needs_user",
                ends,
                f"The sign-in of {server} ends on {utc_text(ends)[:10]}, before it"
                f" is needed. Sign in again: lamplighter connectors sign-in {server}.",
            )
        if ends is not None and ends < needed_until + _SOON:
            return FreshnessReport(
                "expires_soon",
                ends,
                f"The sign-in of {server} ends on {utc_text(ends)[:10]}.",
            )
        if given.refreshed:
            return FreshnessReport("refreshed", ends, f"{server} was refreshed.")
        return FreshnessReport("fresh", ends, f"{server} is signed in.")

    async def _locked(
        self, server: str, needed_until: datetime, refused_fp: str | None
    ) -> _Given | Failure:
        """Give a token that lasts until `needed_until`, under both of its locks."""
        record = self._servers.get(server)
        if record is None or record.sign_in.kind == "none":
            return _failed("invalid_input", f"{server} has no sign-in here.")
        async with self._locks[server]:
            held_file = await take_file_lock(self._lock_folder, server, self._clock)
            if isinstance(held_file, Failure):
                return held_file
            try:
                return await self._under_locks(server, record, needed_until, refused_fp)
            finally:
                release_file_lock(held_file)

    async def _under_locks(
        self,
        server: str,
        record: ServerSignIn,
        needed_until: datetime,
        refused_fp: str | None,
    ) -> _Given | Failure:
        read = await self._read_item(server, record)
        if isinstance(read, Failure):
            return read
        item, value = read
        if isinstance(item, StaticItem):
            return self._static(server, item, refused_fp)
        held = _held_of(item)
        if (
            held is not None
            and _lasts(held, needed_until)
            and held.token_fp != refused_fp
        ):
            # Another process, or another caller here, refreshed already.
            self._held[server] = held
            return _Given(held, refreshed=False)
        assert isinstance(record.sign_in, OAuthSignIn), "an OAuth item is bound to one"
        return await _all_of(
            self._refreshed(server, record.sign_in, item, fingerprint(value))
        )

    async def _read_item(
        self, server: str, record: ServerSignIn
    ) -> tuple[Item, Secret] | Failure:
        """Read the server's item, after saving an unsaved one if nobody wrote since."""
        found = await asyncio.to_thread(self._secrets.get, item_name(server))
        unsaved = self._unsaved.get(server)
        # A failed read says nothing of who wrote, so an unsaved item is
        # kept through it: a locked Keychain must not lose a rotated token.
        if unsaved is not None and isinstance(found, Secret):
            if fingerprint(found) != unsaved.began_from:
                # A sign-in or another process wrote the item since the
                # refresh began, and theirs stands.
                del self._unsaved[server]
            else:
                saved = await _all_of(self._saved_late(server, unsaved))
                if saved is not None:
                    return saved
                found = unsaved.value
        if isinstance(found, Failure) and found.kind != "needs_user":
            return found
        if isinstance(found, Failure):
            return _failed(
                "needs_user",
                f"There is no saved sign-in of {server} that can be read. Unlock the"
                f" Keychain if it is locked, or sign in: lamplighter connectors"
                f" sign-in {server}.",
            )
        item = decoded(server, found)
        if isinstance(item, str):
            return _failed("needs_user", item)
        refusal = binding_refusal(
            server, item, bound_values(record.sign_in, record.transport)
        )
        if refusal is not None:
            return _failed("needs_user", refusal)
        for secret in _secrets_of(item):
            self._on_new_secret(secret)
        return item, found

    async def _saved_late(self, server: str, unsaved: _Unsaved) -> Failure | None:
        """Save an unsaved item, forgetting it only once the Keychain has it.

        It runs inside `_all_of`, so a cancel does not free the locks while
        the write may still land.
        """
        saved = await asyncio.to_thread(
            self._secrets.put, item_name(server), unsaved.value
        )
        if saved is not None:
            return _failed(
                "unavailable",
                f"The new sign-in of {server} could not be saved: {saved.message}",
            )
        del self._unsaved[server]
        return None

    def _static(
        self, server: str, item: StaticItem, refused_fp: str | None
    ) -> _Given | Failure:
        # A service gives a typed token's day with no hour, so the token
        # lasts to the end of that day in UTC.
        ends = (
            None
            if item.expires_on is None
            else datetime.combine(date.fromisoformat(item.expires_on), time(), UTC)
            + timedelta(days=1)
        )
        if ends is not None and ends <= self._clock.now():
            return _failed(
                "needs_user",
                f"The token of {server} expired on {item.expires_on}. Sign in again:"
                f" lamplighter connectors sign-in {server}.",
            )
        token_fp = fingerprint(item.token)
        if token_fp == refused_fp:
            # A typed token has no refresh, so only you can give a new one.
            return _failed(
                "needs_user",
                f"{server} turned down the token you typed. Sign in again:"
                f" lamplighter connectors sign-in {server}.",
            )
        # Held until its day ends, or for the process's life when it has no
        # day. A token typed since, here or in another process, is read at
        # the next renew, which a refused token brings.
        held = _Held(item.token, token_fp, ends, ends)
        self._held[server] = held
        return _Given(held, refreshed=False)

    async def _refreshed(
        self, server: str, sign_in: OAuthSignIn, item: OAuthItem, began_from: str
    ) -> _Given | Failure:
        """Refresh, then save the new item before any of its tokens is used."""
        got = await refresh(self._http, server, sign_in, item, self._clock.now())
        if isinstance(got, Failure):
            return got
        new = _with(item, got)
        value = encoded(server, new)
        if isinstance(value, str):
            return _failed("unavailable", value)
        held = _held_of(new)
        assert held is not None, "a refreshed item holds its access token"
        for secret in _secrets_of(new):
            self._on_new_secret(secret)
        saved = await asyncio.to_thread(self._secrets.put, item_name(server), value)
        if saved is not None:
            # Kept, never used, until the next read finds nobody wrote the
            # item since, so a rotated refresh token is not lost.
            self._unsaved[server] = _Unsaved(value, began_from)
            return _failed(
                "unavailable",
                f"The new sign-in of {server} could not be saved: {saved.message}",
            )
        self._held[server] = held
        return _Given(held, refreshed=True)


async def _all_of[T](work: Awaitable[T]) -> T:
    """Run `work` to its end even when the caller is cancelled, then pass the cancel on.

    So a stop pressed while the service's answer is on its way, or while
    `put` saves it, does not throw away tokens the service already gave.
    """
    task = asyncio.ensure_future(work)
    cancelled = False
    while not task.done():
        try:
            await asyncio.shield(task)
        except asyncio.CancelledError:
            cancelled = True
    if cancelled:
        raise asyncio.CancelledError
    return task.result()


def _with(item: OAuthItem, got: Refreshed) -> OAuthItem:
    """Give the item after a refresh, keeping the old refresh token if none came.

    Google gives no new refresh token, and keeps the old one valid.
    """
    if got.refresh_token is None:
        return replace(
            item,
            access_token=got.access_token,
            access_expires_at=utc_text(got.access_expires_at),
        )
    return replace(
        item,
        refresh_token=got.refresh_token,
        refresh_expires_at=(
            None if got.refresh_expires_at is None else utc_text(got.refresh_expires_at)
        ),
        access_token=got.access_token,
        access_expires_at=utc_text(got.access_expires_at),
    )


def _held_of(item: OAuthItem) -> _Held | None:
    if item.access_token is None or item.access_expires_at is None:
        return None
    ends = (
        None
        if item.refresh_expires_at is None
        else datetime.fromisoformat(item.refresh_expires_at)
    )
    return _Held(
        item.access_token,
        fingerprint(item.access_token),
        datetime.fromisoformat(item.access_expires_at),
        ends,
    )


def _lasts(held: _Held, until: datetime) -> bool:
    return held.runs_out is None or held.runs_out > until


def _secrets_of(item: Item) -> list[Secret]:
    if isinstance(item, StaticItem):
        return [item.token]
    held = [item.refresh_token, item.client_secret, item.access_token]
    return [secret for secret in held if secret is not None]


def _failed(kind: FailureKind, message: str) -> Failure:
    return Failure(kind, "none", message, _SOURCE)
