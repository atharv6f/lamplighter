"""Keeps your ChatGPT sign-in good, and asks what your plan may use."""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import timedelta
from typing import Any, cast

import httpx

from lamplighter.adapters.chatgpt.saved import (
    APP_ITEM,
    SIGN_IN_ITEM,
    App,
    PlanSignIn,
    app_as_item,
    app_from_item,
    as_item,
    from_item,
)
from lamplighter.adapters.chatgpt.sign_in import new_app
from lamplighter.adapters.chatgpt.tokens import (
    NOT_SIGNED_IN,
    RESOURCE,
    SIGN_IN_AGAIN,
    SOURCE,
    failed,
    renewed,
    revoked,
)
from lamplighter.adapters.json_ask import ask_json
from lamplighter.adapters.run_to_end import run_to_end
from lamplighter.adapters.sign_in_lock import release_file_lock, take_file_lock
from lamplighter.adapters.wire_json import Unreadable, as_object, list_or_empty
from lamplighter.ports import (
    Clock,
    Failure,
    OfferedModel,
    Secret,
    SecretStore,
    is_missing,
)

_log = logging.getLogger(__name__)
# A token with less left than this is renewed first, so no call starts with
# one that runs out on its way.
_MARGIN = timedelta(seconds=60)
_ASK_SECONDS = 10
_MOST_MODELS = 200
_LEFT_THERE = (
    "ChatGPT could not be told, so Lamplighter may still be listed there."
    " Disconnect it in ChatGPT's settings."
)


@dataclass(frozen=True, slots=True)
class PlanParts:
    """What the plan works on.

    `held` gives the sign-in this process uses now, as the Keychain has it,
    and `hold` replaces it, with None for a sign-in that has ended. `store`
    is the Keychain. `lock_folder` holds the lock that every process of yours
    takes before it renews the sign-in. `on_new_secret` is told of each token
    before it is used. `entropy(n)` gives n random bytes.
    """

    held: Callable[[], Secret | None]
    hold: Callable[[Secret | None], None]
    store: SecretStore
    http: httpx.AsyncClient
    clock: Clock
    lock_folder: str
    on_new_secret: Callable[[Secret], None]
    entropy: Callable[[int], bytes]


class ChatGptPlan:
    """Your ChatGPT plan. Satisfies KeyCheck and ModelList.

    The key of those ports is the saved sign-in, as the Keychain has it.

    A refresh token is good for one use, so each renewal is written to the
    Keychain before the lock is let go, and a stop in the middle waits for it.
    """

    def __init__(self, parts: PlanParts) -> None:
        """Take what the plan works on. Nothing is read or asked yet."""
        self._parts = parts
        self._lock = asyncio.Lock()
        # An access token OpenAI refused before its time was over.
        self._refused: str | None = None
        # A renewal the Keychain did not take: the item it began from, and
        # the new one, which is the only copy of the new tokens.
        self._unsaved: tuple[Secret, Secret] | None = None
        # The tokens this process got last. The Keychain may have had no room
        # for the access token among them.
        self._latest: PlanSignIn | None = None
        # The item whose tokens were told last, since telling is not free.
        self._told: Secret | None = None
        # The questions still on their way, each kept until it has its answer.
        self._asked: set[asyncio.Task[tuple[OfferedModel, ...] | Failure]] = set()

    def access(self) -> Secret | None:
        """Give the access token held now. Call `ready` first, so it is a good one."""
        held = self._parts.held()
        sign_in = None if held is None else self._whole(held)
        return None if sign_in is None else sign_in.access

    async def ready(self) -> Failure | None:
        """Renew the sign-in held now if it has to be, and say why it can't be used.

        A Failure of kind `needs_user` means that you have to sign in again.
        """
        held = self._parts.held()
        if held is None:
            return failed("needs_user", NOT_SIGNED_IN)
        found = await self._good(held)
        return found if isinstance(found, Failure) else None

    def refuse(self) -> None:
        """Take the access token held now as no longer good, so it is renewed."""
        token = self.access()
        self._refused = None if token is None else token.reveal()

    async def check(self, key: Secret) -> Failure | None:
        """Say whether OpenAI takes the sign-in."""
        found = await self.offered(key)
        return found if isinstance(found, Failure) else None

    async def offered(self, key: Secret) -> tuple[OfferedModel, ...] | Failure:
        """Give the models your plan may use, in OpenAI's own order.

        A renewal that takes longer goes on alone: cut short, it would lose
        the only good tokens.
        """
        asked = asyncio.create_task(self._offered(key))
        self._asked.add(asked)
        asked.add_done_callback(self._asked.discard)
        done, _ = await asyncio.wait({asked}, timeout=_ASK_SECONDS)
        if not done:
            return failed("unavailable", "ChatGPT did not answer in time.")
        return asked.result()

    async def _offered(self, key: Secret) -> tuple[OfferedModel, ...] | Failure:
        sign_in = await self._good(key)
        if isinstance(sign_in, Failure):
            return sign_in
        assert sign_in.access is not None, "a good sign-in has an access token"
        http = self._parts.http
        headers = {"authorization": f"Bearer {sign_in.access.reveal()}"}
        sent = http.build_request("GET", f"{RESOURCE}/models", headers=headers)
        answer = await ask_json(http, "ChatGPT", sent, SOURCE)
        if isinstance(answer, Failure):
            return answer
        status, body = answer
        if status == 401:
            return failed("needs_user", SIGN_IN_AGAIN)
        models = _listed(body)
        if status != 200 or not models:
            return failed("unavailable", "ChatGPT gave no list of models.")
        return models

    async def app(self) -> App | Failure:
        """Give this app's registration, or a new one where there is none."""
        found = await asyncio.to_thread(self._parts.store.get, APP_ITEM)
        if not isinstance(found, Failure):
            return app_from_item(found)
        return new_app(self._parts.entropy) if is_missing(found) else found

    async def keep_app(self, app: App) -> Failure | None:
        """Write this app's registration into the Keychain."""
        put = self._parts.store.put
        return await asyncio.to_thread(put, APP_ITEM, app_as_item(app))

    async def sign_out(self) -> str | None | Failure:
        """End the sign-in at OpenAI and take it out of the Keychain.

        It is taken out even when OpenAI could not be told, and then the
        answer is a line on what is left there.
        """
        return await self._locked(self._signed_out)

    async def save(self, sign_in: PlanSignIn) -> Failure | None:
        """Write a new sign-in into the Keychain, in place of any before it."""

        async def write() -> Failure | None:
            self._tell(sign_in)
            store = self._parts.store
            return await asyncio.to_thread(store.put, SIGN_IN_ITEM, as_item(sign_in))

        return await self._locked(write)

    async def _good(self, item: Secret) -> PlanSignIn | Failure:
        """Give the sign-in of `item` once its access token is good for a while."""
        sign_in = self._lasting(item)
        if sign_in is not None and self._unsaved is None:
            return sign_in
        return await self._locked(self._renewed)

    def _whole(self, item: Secret) -> PlanSignIn | None:
        """Give the sign-in of `item`, with the access token it had no room for."""
        sign_in, latest = from_item(item), self._latest
        if sign_in is None or sign_in.access is not None or latest is None:
            return sign_in
        same = latest.refresh.reveal() == sign_in.refresh.reveal()
        return latest if same else sign_in

    def _lasting(self, item: Secret) -> PlanSignIn | None:
        sign_in = self._whole(item)
        if sign_in is None or sign_in.access is None:
            return None
        if sign_in.access.reveal() == self._refused:
            return None
        if item is not self._told:
            self._tell(sign_in)
            self._told = item
        lasts = sign_in.runs_out > self._parts.clock.now() + _MARGIN
        return sign_in if lasts else None

    async def _locked[T](self, work: Callable[[], Awaitable[T]]) -> T | Failure:
        """Run `work` to its end with no other renewal here or in another process."""
        async with self._lock:
            parts = self._parts
            folder, clock = parts.lock_folder, parts.clock
            held_file = await take_file_lock(folder, SIGN_IN_ITEM, clock, SOURCE)
            if isinstance(held_file, Failure):
                return held_file
            try:
                return await run_to_end(work())
            finally:
                release_file_lock(held_file)

    async def _renewed(self) -> PlanSignIn | Failure:
        item = await self._newest()
        if item is None:
            self._parts.hold(None)
            return failed("needs_user", NOT_SIGNED_IN)
        if isinstance(item, Failure):
            return item
        self._parts.hold(item)
        # Another process may have renewed it since, or you signed in again.
        lasting = self._lasting(item)
        if lasting is not None:
            return lasting
        old = from_item(item)
        app = await self.app()
        if isinstance(app, Failure):
            return app
        if old is None or app.client is None:
            new = failed("needs_user", SIGN_IN_AGAIN)
        else:
            now = self._parts.clock.now()
            new = await renewed(self._parts.http, app.client, old, now)
        if isinstance(new, Failure):
            if new.kind == "needs_user":
                # As a key its provider refused, it is held no longer.
                self._parts.hold(None)
            return new
        self._tell(new)
        self._latest = new
        await self._keep(item, as_item(new))
        return new

    async def _newest(self) -> Secret | None | Failure:
        """Read the sign-in, after writing one the Keychain did not take before.

        None means that there is none.
        """
        found = await asyncio.to_thread(self._parts.store.get, SIGN_IN_ITEM)
        if isinstance(found, Failure):
            return None if is_missing(found) else found
        if self._unsaved is None:
            return found
        began_from, new = self._unsaved
        if found.reveal() != began_from.reveal():
            # A sign-in or another process wrote it since, and theirs stands.
            self._unsaved = None
            return found
        await self._keep(began_from, new)
        return new

    async def _keep(self, began_from: Secret, new: Secret) -> None:
        self._parts.hold(new)
        saved = await asyncio.to_thread(self._parts.store.put, SIGN_IN_ITEM, new)
        if saved is None:
            self._unsaved = None
            return
        _log.warning("The new ChatGPT tokens were not saved: %s", saved.message)
        self._unsaved = (began_from, new)

    async def _signed_out(self) -> str | None | Failure:
        store, http = self._parts.store, self._parts.http
        found = await asyncio.to_thread(store.get, SIGN_IN_ITEM)
        old = None if isinstance(found, Failure) else from_item(found)
        app = await self.app()
        note = None
        if old is not None and not isinstance(app, Failure) and app.client is not None:
            self._tell(old)
            note = await revoked(http, app.client, old)
        removed = await asyncio.to_thread(store.remove, SIGN_IN_ITEM)
        if removed is not None:
            return removed
        self._unsaved = None
        return None if note is None else _LEFT_THERE

    def _tell(self, sign_in: PlanSignIn) -> None:
        self._parts.on_new_secret(sign_in.refresh)
        if sign_in.access is not None:
            self._parts.on_new_secret(sign_in.access)


def _listed(body: object) -> tuple[OfferedModel, ...]:
    """Give the models of an answer that ChatGPT itself lists for you.

    It names more, such as one for its own reviews, and marks them.
    """
    try:
        rows = [as_object(row) for row in list_or_empty(as_object(body).get("models"))]
    except Unreadable:
        return ()
    models: dict[str, OfferedModel] = {}
    for row in rows[:_MOST_MODELS]:
        slug, label = row.get("slug"), row.get("display_name")
        if row.get("visibility") == "list" and isinstance(slug, str) and slug:
            name = label if isinstance(label, str) and label else None
            models.setdefault(slug, OfferedModel(slug, None, name, _sees(row)))
    return tuple(models.values())


def _sees(row: dict[str, Any]) -> bool:
    # ChatGPT's own programs read a model that says nothing of what it takes
    # as one that takes text and images:
    # https://github.com/openai/codex/blob/main/codex-rs/protocol/src/openai_models.rs
    takes = row.get("input_modalities")
    return not isinstance(takes, list) or "image" in cast(list[object], takes)
