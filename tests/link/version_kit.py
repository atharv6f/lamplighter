"""The version in use as a test's link holds it: a settings file, stores in memory."""

import asyncio
import tempfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast
from zoneinfo import ZoneInfo

from lamplighter.adapters import CountingIds
from lamplighter.adapters.in_memory import (
    InMemoryConfigStore,
    InMemoryEventLog,
    InMemoryInbox,
    InMemoryJobLedger,
    InMemoryLedger,
    InMemoryRolloutLedger,
)
from lamplighter.adapters.in_memory.memory_store import InMemoryMemoryStore
from lamplighter.adapters.sqlite import SqliteActStore
from lamplighter.app.comment_delete import NO_HELPERS, CommentDelete
from lamplighter.app.config import read_place
from lamplighter.app.config_record import read_draft, refused_config
from lamplighter.app.draft_in_use import VersionStores
from lamplighter.app.link import (
    ACTS,
    ActRunner,
    LinkContext,
    OwnParts,
    RunnerParts,
    SignalHub,
)
from lamplighter.app.link.own_parts import WireSources
from lamplighter.app.link.settings_parts import SettingsParts
from lamplighter.app.link.wire_bench import BenchBook
from lamplighter.app.link.wire_deleted import kept_things
from lamplighter.app.link.wire_models import ModelsParts
from lamplighter.app.link.wire_privacy import PrivacyParts
from lamplighter.app.link.wire_usage import UsageParts
from lamplighter.app.main import bare_artifact_stores
from lamplighter.core import NO_LIMITS, DailyCaps, DayCaps, Held
from lamplighter.core.link import LEVELS, Challenges
from lamplighter.core.link.use_tally import OwnUse
from lamplighter.ports import (
    Event,
    EventLog,
    Failure,
    JsonObject,
    NewEvent,
    RolloutRow,
    rollout_state,
)
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import (
    ConfigUseDraftParams,
    Confirm,
    DeletedBringBackParams,
    DeletedEmptyParams,
    InstructionsSaveParams,
    ModelAssignFromAppParams,
    ModelAssignFromProviderParams,
    ModelAssignParams,
    ModelCancelDownloadParams,
    ModelChooseParams,
    ModelDeleteFileParams,
    ModelDownloadParams,
    ModelRenameParams,
    ModelStopTestParams,
    ModelTestParams,
    PermissionSetParams,
    PresenceProof,
    PrivacySetKeepHereParams,
    RuleRemoveParams,
    SkillAddParams,
    SkillGoBackParams,
    SkillLetOutParams,
    SkillRemoveParams,
    SkillSaveParams,
    SkillSwitchParams,
    Status,
    UsageSetLimitsParams,
    WorkPauseParams,
    WorkResumeParams,
)
from tests.config_kit import settings_file
from tests.fake_clock import FakeClock
from tests.link.feeds import quiet_feed
from tests.link.no_operations import no_long_work
from tests.link.outbox_parts import outbox_parts
from tests.link.settings_kit import settings_parts
from tests.loop_kit import Loop
from tests.rollout_kit import override
from tests.settings_text import GOOD
from tests.sqlite.helpers import opened

REVISION = "b" * 40
# The types of event that carry their own id when saved.
_OWN_IDS = frozenset(
    {"user_message", "approval_answered", "answer_not_taken", "wake_checked"}
)
LIMIT = 200_000
CLIENT = "Made-up Mac app"
# The params of each act a test runs, by its call.
PARAMS: dict[str, Any] = {
    "config.use_draft": ConfigUseDraftParams,
    "permission.set": PermissionSetParams,
    "rule.remove": RuleRemoveParams,
    "instructions.save": InstructionsSaveParams,
    "skill.save": SkillSaveParams,
    "skill.go_back": SkillGoBackParams,
    "skill.remove": SkillRemoveParams,
    "deleted.bring_back": DeletedBringBackParams,
    "deleted.empty": DeletedEmptyParams,
    "skill.switch": SkillSwitchParams,
    "skill.let_out": SkillLetOutParams,
    "skill.add": SkillAddParams,
    "model.choose": ModelChooseParams,
    "model.assign": ModelAssignParams,
    "model.assign_from_app": ModelAssignFromAppParams,
    "model.assign_from_provider": ModelAssignFromProviderParams,
    "model.download": ModelDownloadParams,
    "model.cancel_download": ModelCancelDownloadParams,
    "model.delete_file": ModelDeleteFileParams,
    "model.rename": ModelRenameParams,
    "model.test": ModelTestParams,
    "model.stop_test": ModelStopTestParams,
    "usage.set_limits": UsageSetLimitsParams,
    "privacy.set_keep_here": PrivacySetKeepHereParams,
    "work.pause": WorkPauseParams,
    "work.resume": WorkResumeParams,
}


def version_stores(folder: Path, text: str = GOOD) -> VersionStores:
    """Give the settings `text` in `folder`, your own folder beside them, no config."""
    settings = settings_file(folder, text)
    return VersionStores(
        settings=settings,
        own_dir=Path(read_place(settings).own_dir),
        writes_done=folder / "folder_written",
        configs=InMemoryConfigStore(refused_config),
        rollout=InMemoryRolloutLedger(),
        ids=CountingIds("row"),
        clock=FakeClock(),
        revision=REVISION,
    )


def made_up_version(
    folder: Path, text: str = GOOD
) -> Callable[[WireSources], VersionStores]:
    """Give a wire of a version in use with settings of its own, `text`, in `folder`.

    A test's service runs made-up models, which its own settings may not hold.
    A chat it starts still asks which model is your main one.
    """
    version = version_stores(folder, text)
    put_in_use(version)

    def wire(sources: WireSources) -> VersionStores:
        del sources
        return version

    return wire


def models_running(has_key: bool = True) -> ModelsParts:
    """Give a running service's models' parts: no check, none down, the key read."""
    return ModelsParts(health=dict, down=lambda: {}, has_key=lambda _: has_key)


def usage_parts(log: EventLog, stores: VersionStores) -> UsageParts:
    """Give the usage parts over `log`: no limits, UTC's days."""
    caps = Held(DayCaps())
    zone = ZoneInfo("UTC")
    return UsageParts(
        tally=DailyCaps(log, stores.clock, caps, lambda: zone),
        caps=caps,
        run_limits=Held(NO_LIMITS),
        day_zone=lambda: zone,
        use=OwnUse(log),
    )


def usage_on(loop: Loop) -> UsageParts:
    """Give the usage parts for the tests' link, over its log."""
    return usage_parts(loop.log, version_on(loop))


def privacy_on(loop: Loop) -> PrivacyParts:
    """Give the privacy parts for the tests' link, with no job of its own."""
    del loop
    return PrivacyParts(jobs=InMemoryJobLedger(), alive_now=lambda: None)


def bench_on(loop: Loop) -> BenchBook:
    """Give the tests' link an empty bench book, in a folder of its own."""
    del loop
    return BenchBook(InMemoryLedger(), Path(tempfile.mkdtemp(prefix="bench-")))


def models_on(loop: Loop) -> ModelsParts:
    """Give the models' parts for the tests' link."""
    del loop
    return models_running()


def version_on(loop: Loop) -> VersionStores:
    """Give the version's stores for the tests' link, in a folder of its own."""
    del loop
    return version_stores(Path(tempfile.mkdtemp(prefix="version-")))


def stored(stores: VersionStores, record: JsonObject) -> str:
    """Store the record, and give its id."""
    found = asyncio.run(stores.configs.put(record))
    assert isinstance(found, str), found
    return found


def rows_of(stores: VersionStores) -> list[RolloutRow]:
    """Give the rollout's rows, which must be readable."""
    found = asyncio.run(stores.rollout.rows())
    assert not isinstance(found, Failure), found
    return list(found)


def put_in_use(stores: VersionStores) -> str:
    """Put the settings file as it is in use, and give its config's id."""
    draft = read_draft(stores.settings)
    assert not isinstance(draft, str), draft
    config_id = stored(stores, draft.record)
    row = override(config_id, rollout_state(rows_of(stores)).active)
    refused = asyncio.run(stores.rollout.append(row))
    assert refused is None, refused
    return config_id


def skill_in_use(stores: VersionStores, name: str, file: str) -> None:
    """Put a skill with this whole SKILL.md in your folder and in use."""
    folder = stores.own_dir / "skills" / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "SKILL.md").write_text(file)
    put_in_use(stores)


async def _no_status() -> Status | Failure:
    raise AssertionError("the version in use reads no status")


@dataclass
class VersionLink:
    """The version's stores, a link context holding them, and the act runner."""

    stores: VersionStores
    context: LinkContext
    runner: ActRunner
    requests: list[int]

    def act(self, call: str, **given: Any) -> object:
        """Run the act `call` with params `given`, under a new request id."""
        self.requests[0] += 1
        params = PARAMS[call](request_id=f"req-{self.requests[0]}", **given)
        return asyncio.run(self.runner.run(call, params, CLIENT))

    def edit(self, added: str) -> None:
        """Add to the settings file by hand, as you would."""
        path = self.stores.settings
        path.write_text(path.read_text() + added)

    def draft_put_in_use(self) -> str:
        """Put your draft in use as it is, by an override row, as `config use` does."""
        return put_in_use(self.stores)

    def saved(self, events: Sequence[Event]) -> None:
        """Save made-up events to the link's log, each batch of one session."""
        log = self.context.log
        for event in events:
            new = NewEvent(
                type=event.type,
                v=event.v,
                payload=event.payload,
                at=event.at,
                run_id=event.run_id,
                duration_ms=event.duration_ms,
                cause=event.cause,
                # Only a few types carry their own id; the log makes the rest.
                event_id=event.event_id if event.type in _OWN_IDS else None,
            )
            found = asyncio.run(log.append(event.session_id, [new], event.seq - 1))
            assert not isinstance(found, Failure), found


def version_link(
    folder: Path,
    acts: str = "acts.db",
    stores: VersionStores | None = None,
    models: ModelsParts | None = None,
    settings: SettingsParts | None = None,
    more: Sequence[object] = (),
) -> VersionLink:
    """Give a link on the version's stores in `folder`, or on `stores`.

    The link is the running service's, with its models' parts: `models`,
    or those of `models_running`, and your `settings`, or the defaults.
    `more` are the parts of other capabilities a test needs.
    """
    clock = FakeClock()
    log = InMemoryEventLog({}, LIMIT)
    hub = SignalHub()
    stores = version_stores(folder) if stores is None else stores
    connection = opened(folder / acts)
    artifacts = bare_artifact_stores(connection, clock, LIMIT)
    context = LinkContext(
        log=log,
        status=_no_status,
        inbox=InMemoryInbox(LIMIT),
        feed=quiet_feed(log),
        signals=hub,
        ahead=lambda: {},
        **vars(outbox_parts(log, clock)),
        settings=settings_parts() if settings is None else settings,
        operations=no_long_work(hub),
        own=OwnParts(
            [
                stores,
                models or models_running(),
                usage_parts(log, stores),
                PrivacyParts(jobs=InMemoryJobLedger(), alive_now=lambda: None),
                kept_things(
                    connection,
                    InMemoryMemoryStore(),
                    artifacts,
                    CommentDelete(
                        NO_HELPERS, log, SqliteActStore(connection, clock, LIMIT)
                    ),
                    None,
                    folder,
                ),
                *more,
            ]
        ),
    )
    parts = RunnerParts(
        acts=SqliteActStore(connection, clock, LIMIT),
        challenges=Challenges(clock, CountingIds("ch")),
        clock=clock,
        safe=False,
        reading=lambda: False,
        saved=lambda: None,
        lock=asyncio.Lock(),
        ids=CountingIds("op"),
    )
    return VersionLink(stores, context, ActRunner(context, parts, ACTS, LEVELS), [0])


def in_use_link(folder: Path) -> VersionLink:
    """Give a link whose draft is the config in use, as after `config use`."""
    link = version_link(folder)
    link.draft_put_in_use()
    return link


def asked(found: object, level: str) -> tuple[Confirm, list[str]]:
    """Give the yes to the challenge of `level` the act answered, and its lines."""
    assert isinstance(found, Refusal), found
    assert found.reason == "confirmation_needed", found
    challenge = found.challenge
    assert challenge is not None and challenge.level == level, challenge
    proof = PresenceProof(by="touch_id") if level == "strong" else None
    lines = [line.text for line in challenge.statement]
    return Confirm(challenge=challenge.id, proof=proof), lines


def refused(found: object, reason: str) -> Refusal:
    """Give the refusal, which must be for `reason`."""
    assert isinstance(found, Refusal), found
    assert found.reason == reason, found
    return found


def done(found: object) -> str:
    """Give the name in the settings that an act gave a provider's or an app's model."""
    assert isinstance(found, dict), found
    answer = cast(JsonObject, found)
    name = answer["model"]
    assert isinstance(name, str) and answer == {"at_pos": 0, "model": name}, found
    return name
