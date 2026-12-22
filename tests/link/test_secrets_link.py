"""The secrets through the link: listed by name, one taken up again, and a scan."""

import asyncio
import dataclasses
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

from lamplighter.adapters import FakeKeyCheck, FakeSecrets
from lamplighter.adapters.redacting import Redaction
from lamplighter.app.accounts import ACCOUNTS_NAME, Account, read_accounts
from lamplighter.app.link import (
    LinkContext,
    LinkStores,
    LongWork,
    OwnParts,
    Plan,
    Prepared,
    Progress,
    SignalHub,
    Started,
    WireSources,
    Written,
)
from lamplighter.app.link.secrets import (
    ACTS,
    MARKS,
    Taken,
    scan_result,
    secret_list,
    secret_scan,
    take_secret,
)
from lamplighter.app.link.wire_secrets import SecretsParts, wire_secrets
from lamplighter.app.link.wiring import WIRES
from lamplighter.app.model_keys import KeyChecks, held_keys
from lamplighter.app.secret_change import SECRET_NAMES
from lamplighter.core import Held
from lamplighter.ports import Failure, KeyCheck, Secret, owner_wire, utc_text
from lamplighter.ports.json_value import JsonValue
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import (
    ScanResult,
    SecretListParams,
    SecretListReturns,
    SecretScanParams,
    SecretTookParams,
    SecretTookReturns,
)
from lamplighter.ports.owner_records import Secret as SecretRecord
from tests.account_kit import MadeUpAccount, no_checks
from tests.chatgpt.world import World, sign_in
from tests.fake_clock import FakeClock
from tests.link.memory_link import acts_in, memory_bench, runner_on
from tests.link.no_operations import NoOperations
from tests.test_secrets_commands import HIT_ID, MARKER, planted

KEY = "sk-made-up-key-5b1e9f0c7a3d42e8b6c1f09d7e2a4b38"
NEW_KEY = "sk-made-up-key-0a9c3e7d1b5f48a2c6e0d9b7f3a1c5e2"
TOKEN = "123456789:" + "M" * 35
DEEPSEEK = "https://api.deepseek.com"
PING = "https://hc.example.invalid/ping/made-up-0f1e2d3c"


class Shelf:
    """The secrets' parts on a made-up Keychain, and the context to call them on."""

    def __init__(self, folder: Path, keychain: dict[str, str]) -> None:
        self.keychain = FakeSecrets(keychain)
        self.hits: list[tuple[str, str]] = []
        self.redaction = Redaction(
            (), lambda store, name: self.hits.append((store, name))
        )
        self.keys = held_keys(addresses=read_accounts(self.keychain))
        self.held: dict[str, Held[Secret | None]] = {
            "telegram": Held(None),
            "heartbeat": Held(None),
        }
        found = {name: SecretRecord(name=name, set=False) for name in SECRET_NAMES}
        self.checks: dict[str, KeyCheck] = {}
        self.asked: list[Account] = []
        self.parts = SecretsParts(
            keychain=self.keychain,
            redaction=self.redaction,
            keys=self.keys,
            held=self.held,
            found=found,
            folder=folder,
            checks=KeyChecks(self.checks, self.at_account),
        )
        self.bench = memory_bench()
        self.context = dataclasses.replace(
            self.bench.context, own=OwnParts([self.parts])
        )

    def at_account(self, account: Account) -> MadeUpAccount:
        """Give the account asked for, which takes only `NEW_KEY`."""
        self.asked.append(account)
        return MadeUpAccount(NEW_KEY)

    def listed(self) -> SecretListReturns:
        found = asyncio.run(secret_list(self.context, SecretListParams()))
        assert isinstance(found, SecretListReturns), found
        return found

    def took(self, name: str) -> SecretTookReturns | Refusal:
        """Run `secret.took` for `name` as the runner does: prepare, plan, write."""
        prepared = ACTS["secret.took"].handler
        assert isinstance(prepared, Prepared)
        params = SecretTookParams(name=name, request_id=f"r-{name}")

        async def steps() -> SecretTookReturns | Refusal:
            handler = await prepared.prepare(self.context, params, "app")
            if isinstance(handler, Refusal | Failure):
                assert isinstance(handler, Refusal), handler
                return handler
            plan = await handler(self.context, params, "app")
            assert isinstance(plan, Plan), plan
            assert isinstance(plan.way, Written), plan
            written = await plan.way.write()
            assert isinstance(written, SecretTookReturns), written
            return written

        return asyncio.run(steps())

    def rev(self) -> str:
        mark = MARKS["secrets"]

        async def read() -> str | Failure:
            return await mark(self.context)

        found = asyncio.run(read())
        assert isinstance(found, str)
        return found


def test_the_list_gives_each_secret_by_name_in_order_none_checked(
    tmp_path: Path,
) -> None:
    shelf = Shelf(tmp_path, {})
    listed = shelf.listed()
    assert [secret.name for secret in listed.secrets] == list(SECRET_NAMES)
    assert all(
        not s.set and s.works is None and s.checked_at is None for s in listed.secrets
    )
    assert listed.rev == shelf.rev()


def test_a_link_with_no_secrets_parts_lists_none(tmp_path: Path) -> None:
    del tmp_path
    context = memory_bench().context
    found = asyncio.run(secret_list(context, SecretListParams()))
    assert isinstance(found, SecretListReturns)
    assert found.secrets == ()


def test_a_new_key_is_held_scrubbed_and_listed_with_no_restart(tmp_path: Path) -> None:
    shelf = Shelf(tmp_path, {"anthropic": KEY})
    before = shelf.rev()
    took = shelf.took("anthropic")
    assert isinstance(took, SecretTookReturns)
    at = utc_text(shelf.bench.clock.now())
    assert took == SecretTookReturns(
        secret=SecretRecord(name="anthropic", set=True, works=None, checked_at=at),
        at_pos=0,
    )
    held = shelf.keys["anthropic"].get()
    assert held is not None and held.reveal() == KEY
    # A tool's output that repeats it is saved without it.
    saved = shelf.redaction.text("event log", f"the tool said {KEY}")
    assert KEY not in saved
    assert shelf.hits == [("event log", "anthropic")]
    assert shelf.listed().secrets[0] == took.secret
    assert shelf.rev() != before


def test_the_scrubber_knows_a_value_before_any_reader_can_get_it(
    tmp_path: Path,
) -> None:
    shelf = Shelf(tmp_path, {"telegram": TOKEN})
    seen: list[bool] = []

    class Watched(Held[Secret | None]):
        def put(self, value: Secret | None) -> None:
            assert value is not None
            seen.append(shelf.redaction.has_hit(value.reveal().encode()))
            super().put(value)

    shelf.held["telegram"] = Watched(None)
    shelf.took("telegram")
    assert seen == [True]


def test_a_secret_with_a_form_is_checked_against_it(tmp_path: Path) -> None:
    shelf = Shelf(tmp_path, {"telegram": TOKEN, "heartbeat": "not a ping address"})
    took = shelf.took("telegram")
    assert isinstance(took, SecretTookReturns) and took.secret.works is True
    took = shelf.took("heartbeat")
    assert isinstance(took, SecretTookReturns) and took.secret.works is False
    # Held all the same: the channel and the ping check their own form.
    assert shelf.held["heartbeat"].get() is not None


def test_a_key_its_provider_takes_works_and_is_held(tmp_path: Path) -> None:
    shelf = Shelf(tmp_path, {"openai": KEY})
    shelf.checks["openai"] = FakeKeyCheck([KEY])
    took = shelf.took("openai")
    assert isinstance(took, SecretTookReturns) and took.secret.works is True
    assert shelf.keys["openai"].get() is not None


def test_a_key_its_provider_refuses_is_named_so_and_not_held(tmp_path: Path) -> None:
    shelf = Shelf(tmp_path, {"openai": KEY})
    shelf.checks["openai"] = FakeKeyCheck([NEW_KEY])
    took = shelf.took("openai")
    assert isinstance(took, SecretTookReturns)
    assert took.secret.set is True and took.secret.works is False
    assert shelf.keys["openai"].get() is None
    assert shelf.redaction.has_hit(KEY.encode())


def test_a_key_whose_provider_is_away_is_held_and_not_judged(tmp_path: Path) -> None:
    shelf = Shelf(tmp_path, {"openai": KEY})
    check = FakeKeyCheck([])
    check.away = True
    shelf.checks["openai"] = check
    took = shelf.took("openai")
    assert isinstance(took, SecretTookReturns) and took.secret.works is None
    assert shelf.keys["openai"].get() is not None


def test_the_sign_in_to_a_plan_is_renewed_checked_and_held(tmp_path: Path) -> None:
    # Its access token had no room in the Keychain, so the check renews it.
    old = dataclasses.replace(sign_in(0), access=None)
    world = World(tmp_path, old)
    shelf = Shelf(tmp_path, {})
    shelf.keychain.saved |= world.store.saved
    world.store = shelf.keychain
    world.held = shelf.keys["chatgpt"]
    shelf.checks["chatgpt"] = world.plan()
    took = shelf.took("chatgpt")
    assert isinstance(took, SecretTookReturns) and took.secret.works is True
    held = shelf.keys["chatgpt"].get()
    assert held is not None and held.reveal() == world.saved()
    assert world.openai.live == {"made-up-refresh-1"}


def test_a_key_replaced_while_it_was_checked_is_checked_and_used_instead(
    tmp_path: Path,
) -> None:
    shelf = Shelf(tmp_path, {"openai": KEY})
    asked: list[str] = []

    class Slow(FakeKeyCheck):
        async def check(self, key: Secret) -> Failure | None:
            asked.append(key.reveal())
            shelf.keychain.saved["openai"] = Secret("openai", NEW_KEY)
            return await super().check(key)

    shelf.checks["openai"] = Slow([NEW_KEY])
    took = shelf.took("openai")
    assert asked == [KEY, NEW_KEY]
    assert isinstance(took, SecretTookReturns) and took.secret.works is True
    held = shelf.keys["openai"].get()
    assert held is not None and held.reveal() == NEW_KEY


def test_a_secret_taken_out_is_no_longer_held_but_still_scrubbed(
    tmp_path: Path,
) -> None:
    shelf = Shelf(tmp_path, {"anthropic": KEY})
    shelf.took("anthropic")
    del shelf.keychain.saved["anthropic"]
    took = shelf.took("anthropic")
    assert isinstance(took, SecretTookReturns)
    assert took.secret.set is False and took.secret.works is None
    assert took.secret.checked_at is not None
    assert shelf.keys["anthropic"].get() is None
    assert KEY not in shelf.redaction.text("event log", KEY)


def test_a_new_value_replaces_the_held_one_and_both_are_scrubbed(
    tmp_path: Path,
) -> None:
    shelf = Shelf(tmp_path, {"anthropic": KEY})
    shelf.took("anthropic")
    shelf.keychain.saved["anthropic"] = Secret("anthropic", NEW_KEY)
    shelf.took("anthropic")
    held = shelf.keys["anthropic"].get()
    assert held is not None and held.reveal() == NEW_KEY
    scrubbed = shelf.redaction.text("event log", f"{KEY} {NEW_KEY}")
    assert KEY not in scrubbed and NEW_KEY not in scrubbed


def test_the_git_token_has_no_holder_and_is_still_scrubbed(tmp_path: Path) -> None:
    shelf = Shelf(tmp_path, {"github_git": KEY})
    took = shelf.took("github_git")
    assert isinstance(took, SecretTookReturns)
    assert took.secret.set is True and took.secret.works is None
    holders = [*shelf.held.values(), *(holder for _, holder in shelf.keys.items())]
    assert all(holder.get() is None for holder in holders)
    assert shelf.redaction.has_hit(KEY.encode())


def test_a_name_not_of_a_secret_is_refused_and_not_shown_back(tmp_path: Path) -> None:
    shelf = Shelf(tmp_path, {})
    refused = shelf.took(KEY)
    assert isinstance(refused, Refusal) and refused.reason == "bad_request"
    assert KEY not in refused.message.text
    assert shelf.hits == [] and not shelf.redaction.has_hit(KEY.encode())


def test_took_is_saved_once_and_a_repeat_gives_the_same_answer(
    tmp_path: Path,
) -> None:
    shelf = Shelf(tmp_path, {"anthropic": KEY})
    bench = dataclasses.replace(shelf.bench, context=shelf.context)
    runner = runner_on(bench, acts_in(tmp_path, bench))
    params = SecretTookParams(name="anthropic", request_id="r-took")
    first = asyncio.run(runner.run("secret.took", params, "app"))
    assert isinstance(first, dict), first
    assert first["secret"] == owner_wire.to_wire(shelf.parts.found["anthropic"])
    # The repeat gives the saved answer; it does not read the Keychain again.
    del shelf.keychain.saved["anthropic"]
    assert asyncio.run(runner.run("secret.took", params, "app")) == first
    assert shelf.parts.found["anthropic"].set is True


def test_the_scan_names_each_place_and_never_the_value(tmp_path: Path) -> None:
    folder = tmp_path / "store"
    asyncio.run(planted(folder, MARKER))
    shelf = Shelf(folder, {})
    shelf.redaction.add(Secret("anthropic", MARKER))
    given = _scanned(shelf.context)
    assert not isinstance(given, Refusal | Failure), given
    result = owner_wire.read_result(ScanResult, given)
    assert isinstance(result, ScanResult), result
    sha = (folder / "sha").read_text()
    assert result.looked_in == (
        "event log",
        "inbox",
        "effect ledger",
        "blobs",
        "memory",
    )
    assert result.hits == 5
    assert [line.text for line in result.lines] == [
        "event log: sess-a seq 2",
        "inbox: row 2",
        "effect ledger: effect 1",
        f"blobs: {sha}",
        f"memory: {HIT_ID}",
    ]
    assert all(line.source == "harness" for line in result.lines)
    assert MARKER not in str(given)


def test_a_scan_with_no_store_ends_refused(tmp_path: Path) -> None:
    shelf = Shelf(tmp_path / "none", {})
    given = _scanned(shelf.context)
    assert isinstance(given, Refusal) and given.reason == "service_fault"


def test_a_clean_store_gives_no_lines() -> None:
    result = scan_result({"event log": [], "blobs": []})
    assert result == ScanResult(looked_in=("event log", "blobs"), hits=0, lines=())


def _scanned(context: LinkContext) -> JsonValue | Refusal | Failure:
    plan = asyncio.run(
        secret_scan(context, SecretScanParams(request_id="r-scan"), "app")
    )
    assert isinstance(plan, Plan) and isinstance(plan.way, Started), plan
    progress = Progress("op-1", LongWork(NoOperations(), FakeClock(), SignalHub()))
    work = plan.way.work

    async def carried() -> JsonValue | Refusal | Failure:
        return await work(progress)

    return asyncio.run(carried())


def _sources(folder: Path, service: object | None) -> WireSources:
    return WireSources(
        config=cast("object", None),  # type: ignore[arg-type]
        settings_file=folder / "made-up.toml",
        folder=folder,
        clock=FakeClock(),
        code_revision="made-up",
        stores=cast(LinkStores, None),
        service=cast("object", service),  # type: ignore[arg-type]
        # The secrets wire reads no config of the version in use.
        configs=cast(Any, None),
        rollout=cast(Any, None),
    )


def test_the_wire_asks_the_keychain_for_each_secret_it_does_not_hold(
    tmp_path: Path,
) -> None:
    keychain = FakeSecrets({"github_git": KEY, "anthropic": NEW_KEY})
    redaction = Redaction((), lambda store, name: None)
    held = SimpleNamespace(
        keys=held_keys(Secret("deepseek", KEY), addresses={"deepseek": DEEPSEEK}),
        bot_token=Held(Secret("telegram", TOKEN)),
        ping_url=Held(None),
    )
    parts = SimpleNamespace(held=held, secrets=keychain, redaction=redaction)
    checks = no_checks(["openai"])
    sources = dataclasses.replace(
        _sources(tmp_path, SimpleNamespace(parts=parts)),
        built=OwnParts([checks]),
    )
    wired = wire_secrets(sources)
    assert wired is not None
    assert wired.checks is checks
    # A copy with no paid model reads no key at its start: the Keychain says
    # whether it has one, and the scrubber learns it, though nothing holds it.
    assert {name: s.set for name, s in wired.found.items()} == {
        "anthropic": True,
        "openai": False,
        "google": False,
        "openrouter": False,
        "chatgpt": False,
        "deepseek": True,
        "telegram": True,
        "heartbeat": False,
        "github_git": True,
    }
    assert held.keys["anthropic"].get() is None
    assert redaction.has_hit(f"a line with {NEW_KEY} in it".encode())
    assert redaction.has_hit(f"a line with {KEY} in it".encode())
    assert wired.held["telegram"] is held.bot_token
    assert wired.keychain is keychain and wired.redaction is redaction
    assert wired.folder == tmp_path


def test_the_reader_has_no_secrets_parts(tmp_path: Path) -> None:
    assert wire_secrets(_sources(tmp_path, None)) is None


def test_the_wires_list_holds_the_secrets() -> None:
    assert wire_secrets in WIRES


def accounts_at(**addresses: str) -> dict[str, str]:
    """Give the Keychain item that says where each account is."""
    return {ACCOUNTS_NAME: "|".join(f"{name}={at}" for name, at in addresses.items())}


def test_an_account_you_add_is_checked_where_it_is_and_used_at_once(
    tmp_path: Path,
) -> None:
    shelf = Shelf(tmp_path, {**accounts_at(deepseek=DEEPSEEK), "deepseek": NEW_KEY})
    # As it was before you added it.
    shelf.keys.addresses.clear()
    now = shelf.took("deepseek")
    assert isinstance(now, SecretTookReturns)
    assert (now.secret.set, now.secret.works) == (True, True)
    assert shelf.asked == [Account("deepseek", "DeepSeek", DEEPSEEK)]
    held = shelf.keys["deepseek"].get()
    assert held is not None and held.reveal() == NEW_KEY
    assert shelf.keys.addresses == {"deepseek": DEEPSEEK}
    assert shelf.listed().secrets[-1] == now.secret


def test_a_key_the_account_refuses_is_not_held(tmp_path: Path) -> None:
    shelf = Shelf(tmp_path, {**accounts_at(deepseek=DEEPSEEK), "deepseek": KEY})
    now = shelf.took("deepseek")
    assert isinstance(now, SecretTookReturns) and now.secret.works is False
    assert shelf.keys["deepseek"].get() is None


def test_an_account_you_took_out_is_no_longer_listed(tmp_path: Path) -> None:
    shelf = Shelf(tmp_path, {**accounts_at(deepseek=DEEPSEEK), "deepseek": NEW_KEY})
    shelf.took("deepseek")
    shelf.keychain.remove("deepseek")
    shelf.keychain.put(ACCOUNTS_NAME, Secret(ACCOUNTS_NAME, "none"))
    now = shelf.took("deepseek")
    assert isinstance(now, SecretTookReturns) and not now.secret.set
    assert shelf.keys["deepseek"].get() is None and shelf.keys.addresses == {}
    assert "deepseek" not in [secret.name for secret in shelf.listed().secrets]


def test_a_key_with_no_address_is_never_used(tmp_path: Path) -> None:
    shelf = Shelf(tmp_path, {"deepseek": NEW_KEY})
    now = shelf.took("deepseek")
    assert isinstance(now, SecretTookReturns) and not now.secret.set
    assert shelf.keys["deepseek"].get() is None and shelf.asked == []


def test_an_account_that_moves_while_it_is_checked_is_checked_again(
    tmp_path: Path,
) -> None:
    name = "at_models_example_com"
    old, new = "https://models.example.com/v1", "https://models.example.com/v2"
    shelf = Shelf(tmp_path, {**accounts_at(**{name: old}), name: NEW_KEY})
    first = shelf.at_account

    def moved(account: Account) -> MadeUpAccount:
        moved_to = accounts_at(**{name: new})[ACCOUNTS_NAME]
        shelf.keychain.put(ACCOUNTS_NAME, Secret(ACCOUNTS_NAME, moved_to))
        return first(account)

    checks = KeyChecks(shelf.checks, moved)
    shelf.parts = dataclasses.replace(shelf.parts, checks=checks)
    shelf.context = dataclasses.replace(shelf.context, own=OwnParts([shelf.parts]))
    shelf.took(name)
    assert [account.address for account in shelf.asked] == [old, new]
    assert shelf.keys.addresses == {name: new}


def test_take_secret_writes_what_it_gives_into_the_list(tmp_path: Path) -> None:
    shelf = Shelf(tmp_path, {})
    now = take_secret(
        shelf.parts, "telegram", Taken(Secret("telegram", TOKEN), True), "made-up-at"
    )
    assert shelf.parts.found["telegram"] is now
