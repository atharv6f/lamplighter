"""The stored versions, your draft against the one in use, and putting it in use."""

import asyncio
from collections.abc import Coroutine
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from lamplighter.adapters.counting_ids import CountingIds
from lamplighter.adapters.in_memory import InMemoryEventLog, InMemoryInbox
from lamplighter.adapters.sqlite import SqliteActStore
from lamplighter.app.config_record import read_draft
from lamplighter.app.draft_in_use import VersionStores, draft_hash
from lamplighter.app.link import (
    ACTS,
    ActRunner,
    LinkContext,
    OwnParts,
    RunnerParts,
    SignalHub,
)
from lamplighter.app.link.configs import VERSION_COLLECTIONS, config_diff, config_list
from lamplighter.core.link import LEVELS, Challenges
from lamplighter.ports import Failure, OverrideRow, config_record_id
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import (
    ConfigDiffParams,
    ConfigDiffReturns,
    ConfigListParams,
    ConfigListReturns,
    ConfigUseDraftParams,
    Confirm,
    PresenceProof,
    Status,
)
from tests.fake_clock import FakeClock
from tests.link.feeds import quiet_feed
from tests.link.no_operations import no_long_work
from tests.link.outbox_parts import outbox_parts
from tests.link.settings_kit import settings_parts
from tests.link.version_kit import rows_of, stored, version_stores
from tests.rollout_kit import override
from tests.sqlite.helpers import opened

LIMIT = 200_000
CLIENT = "Made-up Mac app"
RULE_LINE = '\n[[policy.rules]]\nid = "mail_out"\ndecision = "allow"\ntool = "shell"\n'


async def _no_status() -> Status | Failure:
    raise AssertionError("the configs read no status")


@dataclass
class Bench:
    """The version's stores, a link context holding them, and the act runner."""

    stores: VersionStores
    context: LinkContext
    runner: ActRunner
    requests: list[int]

    def listed(self) -> ConfigListReturns:
        found = run(config_list(self.context, ConfigListParams()))
        assert isinstance(found, ConfigListReturns), found
        return found

    def diff(self, from_: str, to: str) -> object:
        return run(config_diff(self.context, ConfigDiffParams(from_=from_, to=to)))

    def use(self, confirm: Confirm | None = None, mark: str | None = None) -> object:
        self.requests[0] += 1
        shown = self.listed().draft_hash if mark is None else mark
        assert shown is not None
        params = ConfigUseDraftParams(
            draft_hash=shown, request_id=f"req-{self.requests[0]}", confirm=confirm
        )
        return run(self.runner.run("config.use_draft", params, CLIENT))

    def in_use_now(self) -> str:
        """Put the draft in use as it is, by an override row."""
        draft = read_draft(self.stores.settings)
        assert not isinstance(draft, str), draft
        config_id = stored(self.stores, draft.record)
        refused = run(self.stores.rollout.append(override(config_id, None)))
        assert refused is None, refused
        return config_id

    def edit(self, added: str) -> None:
        """Change the settings file by hand, as you would."""
        path = self.stores.settings
        path.write_text(path.read_text() + added)


def run[T](call: Coroutine[Any, Any, T]) -> T:
    return asyncio.run(call)


def bench(
    tmp_path: Path, acts: str = "acts.db", stores: VersionStores | None = None
) -> Bench:
    clock = FakeClock()
    log = InMemoryEventLog({}, LIMIT)
    hub = SignalHub()
    stores = version_stores(tmp_path) if stores is None else stores
    context = LinkContext(
        log=log,
        status=_no_status,
        inbox=InMemoryInbox(LIMIT),
        feed=quiet_feed(log),
        signals=hub,
        ahead=lambda: {},
        **vars(outbox_parts(log, clock)),
        settings=settings_parts(),
        operations=no_long_work(hub),
        own=OwnParts([stores]),
    )
    parts = RunnerParts(
        acts=SqliteActStore(opened(tmp_path / acts), clock, LIMIT),
        challenges=Challenges(clock, CountingIds("ch")),
        clock=clock,
        safe=False,
        reading=lambda: False,
        saved=lambda: None,
        lock=asyncio.Lock(),
        ids=CountingIds("op"),
    )
    return Bench(stores, context, ActRunner(context, parts, ACTS, LEVELS), [0])


def _strong(found: object) -> tuple[Confirm, list[str]]:
    assert isinstance(found, Refusal), found
    assert found.reason == "confirmation_needed", found
    challenge = found.challenge
    assert challenge is not None and challenge.level == "strong", challenge
    proof = PresenceProof(by="touch_id")
    lines = [line.text for line in challenge.statement]
    return Confirm(challenge=challenge.id, proof=proof), lines


def _refused(found: object, reason: str) -> Refusal:
    assert isinstance(found, Refusal), found
    assert found.reason == reason, found
    return found


# Reading.


def test_before_any_config_is_in_use_the_draft_differs(tmp_path: Path) -> None:
    made = bench(tmp_path)
    found = made.listed()
    assert (found.configs, found.draft_differs, found.draft_problem) == ((), True, None)
    draft = read_draft(made.stores.settings)
    assert not isinstance(draft, str)
    assert found.draft_hash == draft_hash(draft.record, None)


def test_a_draft_in_use_differs_in_nothing_until_you_edit_it(tmp_path: Path) -> None:
    made = bench(tmp_path)
    config_id = made.in_use_now()
    found = made.listed()
    assert [stored.id for stored in found.configs] == [config_id]
    assert found.draft_differs is False
    made.edit(RULE_LINE)
    assert made.listed().draft_differs is True


def test_a_draft_that_does_not_load_says_why_and_has_no_mark(tmp_path: Path) -> None:
    made = bench(tmp_path)
    made.edit("\nnot toml at all\n")
    found = made.listed()
    assert found.draft_differs is True
    assert found.draft_problem is not None and found.draft_problem.text
    assert found.draft_hash is None


def test_the_diff_gives_each_part_and_whether_it_loosens(tmp_path: Path) -> None:
    made = bench(tmp_path)
    config_id = made.in_use_now()
    made.edit(RULE_LINE)
    found = made.diff(config_id, "draft")
    assert isinstance(found, ConfigDiffReturns), found
    (part,) = found.parts
    assert (part.surface, part.target, part.loosens) == ("settings", "policy", True)
    assert part.after is not None and "mail_out" in part.after.text


def test_the_diff_of_a_config_no_one_stored_is_no_such(tmp_path: Path) -> None:
    made = bench(tmp_path)
    _refused(made.diff("f" * 64, "draft"), "no_such")


# Putting it in use.


def test_your_draft_goes_in_use_only_with_your_presence(tmp_path: Path) -> None:
    made = bench(tmp_path)
    before = made.in_use_now()
    made.edit(RULE_LINE)
    confirm, lines = _strong(made.use())
    assert lines and "policy" in lines[0]
    found = made.use(confirm)
    assert isinstance(found, dict), found
    draft = read_draft(made.stores.settings)
    assert not isinstance(draft, str)
    assert found["active"] == config_record_id(draft.record)
    last = rows_of(made.stores)[-1]
    assert isinstance(last, OverrideRow)
    assert (last.body.previous, last.body.approved_by.kind) == (before, "you")
    assert made.listed().draft_differs is False


def test_a_draft_edited_after_you_looked_is_refused(tmp_path: Path) -> None:
    made = bench(tmp_path)
    made.in_use_now()
    made.edit(RULE_LINE)
    shown = made.listed().draft_hash
    made.edit(RULE_LINE.replace("mail_out", "mail_in"))
    _refused(made.use(mark=shown), "changed_since_shown")


def test_a_draft_the_config_checks_refuse_is_a_bad_draft(tmp_path: Path) -> None:
    made = bench(tmp_path)
    # It loads, but names a tool that is not there.
    made.edit(RULE_LINE.replace('"shell"', '"made_up_tool"'))
    found = made.listed()
    assert found.draft_problem is not None and found.draft_hash is not None
    _refused(made.use(), "bad_draft")


def test_a_draft_that_does_not_load_is_a_bad_draft(tmp_path: Path) -> None:
    made = bench(tmp_path)
    made.edit("\nnot toml at all\n")
    _refused(made.use(mark="a" * 64), "bad_draft")


def test_the_draft_already_in_use_is_done_with_nothing_stored(tmp_path: Path) -> None:
    made = bench(tmp_path)
    config_id = made.in_use_now()
    count = len(rows_of(made.stores))
    # Even with a mark from before: a change of nothing cannot be stale.
    assert made.use(mark="a" * 64) == {"active": config_id, "at_pos": 0}
    assert len(rows_of(made.stores)) == count


def test_a_repeat_after_a_kill_past_the_override_gets_the_answer(
    tmp_path: Path,
) -> None:
    made = bench(tmp_path)
    made.in_use_now()
    made.edit(RULE_LINE)
    confirm, _ = _strong(made.use())
    params = ConfigUseDraftParams(
        draft_hash=made.listed().draft_hash or "",
        request_id="req-kill",
        confirm=confirm,
    )
    first = run(made.runner.run("config.use_draft", params, CLIENT))
    assert isinstance(first, dict), first
    count = len(rows_of(made.stores))
    # A new act store, as a kill after the override and before the note
    # would leave it: the request is not known.
    after_kill = bench(tmp_path, "acts-after-kill.db", made.stores)
    again = run(after_kill.runner.run("config.use_draft", params, CLIENT))
    assert again == first
    assert len(rows_of(made.stores)) == count


def test_putting_the_draft_in_use_tells_the_pages_that_show_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    made = bench(tmp_path)
    made.in_use_now()
    made.edit(RULE_LINE)
    heard: list[object] = []
    monkeypatch.setattr(made.context.signals, "collections_changed", heard.append)
    confirm, _ = _strong(made.use())
    made.use(confirm)
    assert heard == [VERSION_COLLECTIONS]
