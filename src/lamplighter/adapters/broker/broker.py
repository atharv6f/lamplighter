"""The sign-ins of connector servers, kept in the Keychain, refreshed under a lock."""

import asyncio
from collections.abc import Awaitable, Callable, Collection, Mapping
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, time, timedelta

import httpx

from lamplighter.adapters.broker.item import (
    Item,
    KnownClient,
    OAuthItem,
    StaticItem,
    binding_refusal,
    bound_values,
    decoded,
    encoded,
    fingerprint,
    item_name,
    same_typed_client,
)
from lamplighter.adapters.broker.token_requests import Refreshed, refresh, revoke
from lamplighter.adapters.run_to_end import run_to_end
from lamplighter.adapters.sign_in_lock import release_file_lock, take_file_lock
from lamplighter.ports import (
    Clock,
    Failure,
    FailureKind,
    FreshnessReport,
    OAuthSignIn,
    Secret,
    SecretStore,
    ServerTransport,
    SignedInAs,
    SignIn,
    is_missing,
    utc_text,
    where_to_sign_in,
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
class SignInWritten:
    """A sign-in saved or removed, and a line on the old grant when it still holds.

    `note` is None when the old refresh token was revoked, or there was
    none to revoke. Otherwise it says why the old one may still be valid
    at its service.
    """

    note: str | None


@dataclass(frozen=True, slots=True)
class SavedSignIn:
    """When a saved sign-in was made, when it ends, and whose account it is.

    `ends` is None when it has no end, and `who` when its service did not say.
    """

    since: datetime
    ends: datetime | None
    who: SignedInAs | None


@dataclass(frozen=True, slots=True)
class _Written:
    """A save or removal done under the locks, and the old grant left to revoke."""

    note: str | None
    to_revoke: tuple[OAuthSignIn, OAuthItem] | None


@dataclass(frozen=True, slots=True)
class _Unused:
    """An old item that is there but is not used, and the line that says why."""

    note: str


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
        *,
        unread_files: Collection[str] = (),
    ) -> None:
        """Hold the servers by name, and the parts a refresh uses.

        `unread_files` names the servers whose files do not read now. Their
        sign-ins are unknown, so a sign-out counts each as one that may
        share its client.
        """
        self._servers = dict(servers)
        self._unread_files = tuple(sorted(unread_files))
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
        given = await self._given(server, self._clock.now() + _MARGIN, None)
        return given if isinstance(given, Failure) else given.held.token

    async def renew(self, server: str, refused: Secret) -> Secret | Failure:
        """Give a token other than `refused`, refreshing unless another caller did."""
        given = await self._given(
            server, self._clock.now() + _MARGIN, fingerprint(refused)
        )
        return given if isinstance(given, Failure) else given.held.token

    async def ensure_fresh(
        self, server: str, needed_until: datetime
    ) -> FreshnessReport:
        """Say whether the sign-in holds until `needed_until`, refreshing to show it."""
        given = await self._given(server, needed_until, None)
        if isinstance(given, Failure):
            state = "needs_user" if given.kind == "needs_user" else "unavailable"
            return FreshnessReport(state, None, given.message)
        ends = given.held.sign_in_ends
        if ends is not None and ends < needed_until:
            return FreshnessReport(
                "needs_user",
                ends,
                f"The sign-in of {server} ends on {last_day(ends)}, before it"
                f" is needed. Sign in again {where_to_sign_in(server)}.",
            )
        if ends is not None and ends < needed_until + _SOON:
            return FreshnessReport(
                "expires_soon",
                ends,
                f"The sign-in of {server} ends on {last_day(ends)}.",
            )
        if given.refreshed:
            return FreshnessReport("refreshed", ends, f"{server} was refreshed.")
        return FreshnessReport("fresh", ends, f"{server} is signed in.")

    async def known_client(
        self, server: str, key_of: str | None = None
    ) -> KnownClient | None:
        """Give the client a new sign-in to the server may use again, if any.

        It is the one of the server's own saved sign-in. With none, it is that
        of `key_of`, a server you chose, when a client you typed for one is
        good for the other. It is never taken from another server unasked: a
        Google client works only for the account that made it. Only an item
        made for what its file pins now is read, so a client made for one
        issuer is never sent to another.
        """
        for each in (server, key_of):
            record = None if each is None else self._servers.get(each)
            if each is None or record is None or not self._shares(server, each):
                continue
            item = await self._old_item(each, record)
            if isinstance(item, OAuthItem):
                return KnownClient(item.client_id, item.client_secret)
        return None

    def _shares(self, server: str, other: str) -> bool:
        if server == other:
            return True
        mine, theirs = self._servers.get(server), self._servers[other]
        return mine is not None and same_typed_client(mine.sign_in, theirs.sign_in)

    async def saved_sign_in(self, server: str) -> SavedSignIn | Failure:
        """Give when the saved sign-in was made and when it ends.

        A typed token ends at the start of the day after its date in UTC.

        It reads the item only and sends nothing. A missing item, and one
        not made for what the file pins now, is `needs_user`.
        """
        record = self._record(server)
        if isinstance(record, Failure):
            return record
        item = await self._old_item(server, record)
        if isinstance(item, Failure):
            return item if is_missing(item) else _unreadable(item)
        if isinstance(item, _Unused):
            return _failed("needs_user", f"{server} has no sign-in for its file now.")
        ends = _static_end(item) if isinstance(item, StaticItem) else _held_end(item)
        since = datetime.fromisoformat(item.signed_in_at)
        return SavedSignIn(since, ends, item.who)

    async def signed_in_at(self, server: str) -> datetime | Failure:
        """Give when the saved sign-in was made, as `saved_sign_in` reads it."""
        saved = await self.saved_sign_in(server)
        return saved if isinstance(saved, Failure) else saved.since

    async def save_sign_in(self, server: str, item: Item) -> SignInWritten | Failure:
        """Save a new sign-in's item under both locks, then end the old grant if safe.

        Only a `dynamic` client's old refresh token is revoked: a `typed`
        client may be shared by servers whose grants a revocation could end.
        """
        record = self._record(server)
        if isinstance(record, Failure):
            return record
        value = encoded(server, item)
        if isinstance(value, str):
            return _failed("invalid_input", value)
        return await self._written(
            server, lambda: self._saved(server, record, item, value)
        )

    async def sign_out(self, server: str) -> SignInWritten | Failure:
        """Remove the item under both locks, and revoke it unless another shares it."""
        record = self._record(server)
        if isinstance(record, Failure):
            return record
        return await self._written(server, lambda: self._signed_out(server, record))

    async def sign_out_unread(self, server: str) -> SignInWritten | Failure:
        """Remove the item of a server with no file that reads, under both locks.

        `server` must be a server's name, as the file check allows: the
        lock file's path is made of it.

        No file names its revocation endpoint now, so nothing is revoked, and
        the note says so. A server whose file reads is refused: its sign-out
        is `sign_out`, which can revoke.
        """
        if server in self._servers:
            return _failed("invalid_input", f"The file of {server} reads now.")
        return await self._written(server, lambda: self._forgotten(server))

    def _record(self, server: str) -> ServerSignIn | Failure:
        record = self._servers.get(server)
        if record is None or record.sign_in.kind == "none":
            return _failed("invalid_input", f"{server} has no sign-in here.")
        return record

    async def _given(
        self, server: str, needed_until: datetime, refused_fp: str | None
    ) -> _Given | Failure:
        """Give a token that lasts until `needed_until`, under both of its locks."""
        record = self._record(server)
        if isinstance(record, Failure):
            return record
        return await self._locked(
            server,
            lambda: self._under_locks(server, record, needed_until, refused_fp),
        )

    async def _locked[T](
        self, server: str, work: Callable[[], Awaitable[T]]
    ) -> T | Failure:
        """Run `work` holding the lock here and the lock file across processes."""
        held_file = await self._taken(server)
        if isinstance(held_file, Failure):
            return held_file
        try:
            return await work()
        finally:
            self._let_go(server, held_file)

    async def _written(
        self, server: str, write: Callable[[], Awaitable[_Written | Failure]]
    ) -> SignInWritten | Failure:
        """Run `write` under both locks, then revoke the old grant after them.

        A stop while the locks are awaited stops it all. Once they are held
        the rest runs inside `run_to_end`, so a stop waits for the write and
        then for the revoke: the token a revoke ends is saved nowhere by
        then, and could never be revoked later.
        """
        held_file = await self._taken(server)
        if isinstance(held_file, Failure):
            return held_file
        return await run_to_end(self._write_then_revoke(server, held_file, write))

    async def _write_then_revoke(
        self,
        server: str,
        held_file: int,
        write: Callable[[], Awaitable[_Written | Failure]],
    ) -> SignInWritten | Failure:
        try:
            written = await write()
        finally:
            # The write is done, so a slow service never keeps a refresh in
            # another process waiting on the lock file.
            self._let_go(server, held_file)
        if isinstance(written, Failure):
            return written
        if written.to_revoke is None:
            return SignInWritten(written.note)
        sign_in, old = written.to_revoke
        return SignInWritten(await self._revoked(server, sign_in, old))

    async def _taken(self, server: str) -> int | Failure:
        """Take the lock here, then the lock file, and give the file to `_let_go`."""
        # A server with no file that reads has no lock until its sign-out.
        lock = self._locks.setdefault(server, asyncio.Lock())
        await lock.acquire()
        try:
            held_file = await take_file_lock(
                self._lock_folder, server, self._clock, _SOURCE
            )
        except BaseException:
            # A stop while the file is awaited must not leave this lock held.
            lock.release()
            raise
        if isinstance(held_file, Failure):
            lock.release()
        return held_file

    def _let_go(self, server: str, held_file: int) -> None:
        release_file_lock(held_file)
        self._locks[server].release()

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
        return await run_to_end(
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
                saved = await run_to_end(self._saved_late(server, unsaved))
                if saved is not None:
                    return saved
                found = unsaved.value
        if isinstance(found, Failure) and is_missing(found):
            return _failed(
                "needs_user",
                f"There is no saved sign-in of {server}. Sign in"
                f" {where_to_sign_in(server)}.",
            )
        if isinstance(found, Failure):
            return _unreadable(found)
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

    async def _saved(
        self, server: str, record: ServerSignIn, item: Item, value: Secret
    ) -> _Written | Failure:
        old = await self._old_item(server, record)
        for secret in _secrets_of(item):
            self._on_new_secret(secret)
        saved = await asyncio.to_thread(self._secrets.put, item_name(server), value)
        if saved is not None:
            return saved
        # The new sign-in stands over a token in memory and over a refresh
        # this process could not save, whose grant `old` already holds.
        self._held.pop(server, None)
        self._unsaved.pop(server, None)
        return _left_after_save(server, record.sign_in, old, item)

    async def _signed_out(
        self, server: str, record: ServerSignIn
    ) -> _Written | Failure:
        old = await self._old_item(server, record)
        removed = await asyncio.to_thread(self._secrets.remove, item_name(server))
        if removed is not None:
            return removed
        self._held.pop(server, None)
        self._unsaved.pop(server, None)
        if isinstance(old, _Unused):
            return _Written(old.note, None)
        sign_in = record.sign_in
        if not isinstance(sign_in, OAuthSignIn):
            return _Written(None, None)
        if isinstance(old, Failure):
            # A missing item and a locked, refusing or slow store all look
            # the same here, so the line covers each.
            return _Written(
                f"No saved sign-in of {server} could be read before it was"
                " removed, so none was revoked. If one was saved, it stays valid"
                " at its service until it expires.",
                None,
            )
        if not isinstance(old, OAuthItem):
            return _Written(None, None)
        shared = await self._sharing(server, sign_in, old.client_id)
        if shared is not None:
            return _Written(shared, None)
        return _Written(None, (sign_in, old))

    async def _forgotten(self, server: str) -> _Written | Failure:
        removed = await asyncio.to_thread(self._secrets.remove, item_name(server))
        if removed is not None:
            return removed
        return _Written(
            f"No file of {server} reads, so no sign-in of it was revoked. If one"
            " was saved, it is removed here but stays valid at its service until"
            " it expires or you remove the app's access there.",
            None,
        )

    async def _revoked(
        self, server: str, sign_in: OAuthSignIn, old: OAuthItem
    ) -> str | None:
        """Revoke `old`'s refresh token, and give a line when it still holds."""
        if sign_in.revocation_endpoint is None:
            return (
                f"{server} names no revocation endpoint, so its old sign-in stays"
                " valid there until it expires."
            )
        failed = await revoke(self._http, server, sign_in.revocation_endpoint, old)
        if failed is None:
            return None
        return (
            f"The old sign-in of {server} was not revoked, so it stays valid there"
            f" until it expires: {failed.message}"
        )

    async def _old_item(
        self, server: str, record: ServerSignIn
    ) -> Item | Failure | _Unused:
        """Give the server's newest item when it is made for what the file pins now.

        A failed read is given as it is. An item there that is not used
        comes with a line on why it was not revoked, which shows none of it.
        """
        found = await asyncio.to_thread(self._secrets.get, item_name(server))
        if isinstance(found, Failure):
            return found
        unsaved = self._unsaved.get(server)
        if unsaved is not None and fingerprint(found) == unsaved.began_from:
            # A refresh here could not save the item it got, whose refresh
            # token is the grant's newest, so that one is the one revoked.
            found = unsaved.value
        item = decoded(server, found)
        if isinstance(item, str):
            return _Unused(
                f"The old sign-in of {server} could not be read, so it was not"
                " revoked. It stays valid at its service until it expires."
            )
        bound = bound_values(record.sign_in, record.transport)
        if binding_refusal(server, item, bound) is not None:
            # Its addresses are not the file's now, so nothing of it is sent.
            return _Unused(
                f"The old sign-in of {server} was made for another place in its"
                " file, so it was not revoked. It stays valid at its service"
                " until it expires."
            )
        for secret in _secrets_of(item):
            self._on_new_secret(secret)
        return item

    async def _sharing(
        self, server: str, sign_in: OAuthSignIn, client_id: str
    ) -> str | None:
        """Say why the token may be shared with another server, or None if not.

        A client belongs to one issuer, so only servers that sign in at the
        same issuer are read. One whose item cannot be read counts as one
        that shares it, so a token is never revoked on a guess.
        """
        kept = (
            f"so the token of {server} was not revoked. It stays valid at the"
            " service until it expires or you remove the app's access there."
        )
        for other in self._unread_files:
            if other != server:
                return (
                    f"The file of {other} does not read, so its sign-in may share"
                    f" the client, {kept}"
                )
        for other, record in self._servers.items():
            other_sign_in = record.sign_in
            if (
                other == server
                or not isinstance(other_sign_in, OAuthSignIn)
                or other_sign_in.issuer != sign_in.issuer
            ):
                continue
            found = await asyncio.to_thread(self._secrets.get, item_name(other))
            item = found if isinstance(found, Failure) else decoded(other, found)
            if not isinstance(item, OAuthItem | StaticItem):
                return (
                    f"No sign-in of {other}, at the same issuer, could be read, and"
                    f" one may share the client, {kept}"
                )
            for secret in _secrets_of(item):
                self._on_new_secret(secret)
            if isinstance(item, OAuthItem) and item.client_id == client_id:
                return f"The sign-in of {other} uses the same client, {kept}"
        return None

    async def _saved_late(self, server: str, unsaved: _Unsaved) -> Failure | None:
        """Save an unsaved item, forgetting it only once the Keychain has it.

        It runs inside `run_to_end`, so a cancel does not free the locks while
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
        ends = _static_end(item)
        if ends is not None and ends <= self._clock.now():
            return _failed(
                "needs_user",
                f"The token of {server} expired on {item.expires_on}. Sign in again"
                f" {where_to_sign_in(server)}.",
            )
        token_fp = fingerprint(item.token)
        if token_fp == refused_fp:
            # A typed token has no refresh, so only you can give a new one.
            return _failed(
                "needs_user",
                f"{server} turned down the token you typed. Sign in again"
                f" {where_to_sign_in(server)}.",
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


def _left_after_save(
    server: str, sign_in: SignIn, old: Item | Failure | _Unused, new: Item
) -> _Written:
    """Say what is left of the old sign-in once the new one is saved."""
    if isinstance(old, _Unused):
        return _Written(old.note, None)
    if not isinstance(sign_in, OAuthSignIn) or not isinstance(new, OAuthItem):
        return _Written(None, None)
    if isinstance(old, Failure):
        # A missing item and a locked, refusing or slow store all look the
        # same here, so even a first sign-in is given this line.
        return _Written(
            f"No old sign-in of {server} could be read before the new one was"
            " saved, so none was revoked. If one was saved, it stays valid at"
            " its service until it expires.",
            None,
        )
    if (
        not isinstance(old, OAuthItem)
        # A service may give the same refresh token again, and
        # revoking it would end the new sign-in.
        or fingerprint(old.refresh_token) == fingerprint(new.refresh_token)
    ):
        return _Written(None, None)
    if sign_in.client == "typed":
        # A typed client may be shared by servers whose grants a revocation
        # could end, and Google ends every grant of a client at one.
        return _Written(
            f"The client of {server} is one you typed, which other servers may"
            " share, so its old sign-in was not revoked. It stays valid at the"
            " service until it expires or you remove the app's access there.",
            None,
        )
    return _Written(None, (sign_in, old))


def _held_of(item: OAuthItem) -> _Held | None:
    if item.access_token is None or item.access_expires_at is None:
        return None
    return _Held(
        item.access_token,
        fingerprint(item.access_token),
        datetime.fromisoformat(item.access_expires_at),
        _held_end(item),
    )


def _held_end(item: OAuthItem) -> datetime | None:
    """Give when an OAuth sign-in ends: its refresh token's end, if it has one."""
    if item.refresh_expires_at is None:
        return None
    return datetime.fromisoformat(item.refresh_expires_at)


def _static_end(item: StaticItem) -> datetime | None:
    """Give when a typed token ends.

    Only the day is kept, so the token is held to last to the end of it in
    UTC. One that ends earlier that day is turned down by its server.
    """
    if item.expires_on is None:
        return None
    day = date.fromisoformat(item.expires_on)
    return datetime.combine(day, time(), UTC) + timedelta(days=1)


def last_day(ends: datetime) -> str:
    """Give the last day a sign-in that ends at `ends` is good, as YYYY-MM-DD in UTC.

    A typed token ends at the start of the day after its date, so its own
    date is the day shown.
    """
    return utc_text(ends - timedelta(microseconds=1))[:10]


def _lasts(held: _Held, until: datetime) -> bool:
    return held.runs_out is None or held.runs_out > until


def _secrets_of(item: Item) -> list[Secret]:
    if isinstance(item, StaticItem):
        return [item.token]
    held = [item.refresh_token, item.client_secret, item.access_token]
    return [secret for secret in held if secret is not None]


def _unreadable(found: Failure) -> Failure:
    # A locked Keychain opens again by itself with the Mac, and a new sign-in
    # would not help, so it is never said to need you.
    return replace(found, kind="unavailable")


def _failed(kind: FailureKind, message: str) -> Failure:
    return Failure(kind, "none", message, _SOURCE)
