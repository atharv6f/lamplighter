"""Each built capability's own parts on the tests' link, one line each.

A capability whose handlers read parts of their own adds a line here that
builds them on the test link's stores in memory, so the laws that call
every built handler, in safe mode too, find them.
"""

from collections.abc import Callable, Mapping
from contextlib import AbstractAsyncContextManager
from pathlib import Path
from typing import Never, TextIO
from zoneinfo import ZoneInfo

from lamplighter.adapters import (
    CountingIds,
    FakeImagePreparer,
    FakeSecrets,
    FakeSkillSource,
)
from lamplighter.adapters.in_memory import (
    InMemoryConfigStore,
    InMemoryLedger,
    InMemoryRolloutLedger,
)
from lamplighter.adapters.mcp import ServerLink
from lamplighter.adapters.redacting import Redaction
from lamplighter.app.bench_settings import ROLLOUT_RULE
from lamplighter.app.code_revision import REPO_ROOT
from lamplighter.app.config import Config
from lamplighter.app.config_record import refused_config
from lamplighter.app.connector_changed import LiveRead
from lamplighter.app.connector_file import FileLimits
from lamplighter.app.link import JobsParts, OwnParts
from lamplighter.app.link.attention_sessions import AttentionSessions
from lamplighter.app.link.audit_parts import AuditParts, LabelGiving
from lamplighter.app.link.chat_parts import ChatParts
from lamplighter.app.link.checks_parts import CheckRunning, ChecksParts, CheckTrying
from lamplighter.app.link.files import FileParts
from lamplighter.app.link.images import ImageParts
from lamplighter.app.link.job_drafting import JobDrafting
from lamplighter.app.link.link_coding import LinkCoding
from lamplighter.app.link.quiet_lanes import QuietLanes
from lamplighter.app.link.run_record_parts import RunRecordParts
from lamplighter.app.link.session_shelf import SessionShelf
from lamplighter.app.link.shown_plans import ShownPlans
from lamplighter.app.link.skill_adding import FoundSkills
from lamplighter.app.link.undo_parts import UndoParts, nothing_put_back
from lamplighter.app.link.wire_connectors import (
    ConnectorParts,
    ConnectorSources,
    FolderBroker,
    SignInsHeld,
)
from lamplighter.app.link.wire_developer import DeveloperParts
from lamplighter.app.link.wire_improvement import (
    ImprovementParts,
    LoopRead,
    OwnFolder,
)
from lamplighter.app.link.wire_memory import MemoryParts
from lamplighter.app.link.wire_memory_test import RESULT_FILE, MemoryTestParts
from lamplighter.app.link.wire_protections import ProtectionParts
from lamplighter.app.link.wire_reruns import RerunParts
from lamplighter.app.link.wire_secrets import SecretsParts
from lamplighter.app.link.wire_self_tests import SelfTestParts
from lamplighter.app.link.wire_sites import SignInsKept, SiteParts
from lamplighter.app.loop_parts import LoopParts
from lamplighter.app.model_downloads import DownloadParts, ModelDownloads, ModelHub
from lamplighter.app.model_keys import held_keys
from lamplighter.app.model_set import ModelSet
from lamplighter.app.secret_change import SECRET_NAMES
from lamplighter.core import DEFAULT_SCREEN, Held, NoCoding, Rule
from lamplighter.core.day_tally import DailyCaps, DayCaps
from lamplighter.core.link import FactUses
from lamplighter.ports import (
    Check,
    ConfirmRule,
    Failure,
    Secret,
    ServerTransport,
    SignIn,
)
from lamplighter.ports.owner_records import Secret as SecretRecord
from tests.account_kit import no_checks
from tests.file_readers import FAKE_READERS
from tests.hub_kit import MadeUpHub
from tests.link.version_kit import (
    bench_on,
    models_on,
    privacy_on,
    usage_on,
    version_on,
)
from tests.loop_kit import Loop
from tests.no_changes import NoChanges
from tests.owner_link.no_artifacts import (
    artifact_parts,
    came_back_parts,
    change_parts,
    file_makers,
    handed_call_parts,
    no_things,
    send_parts,
    sheet_parts,
    typing_parts,
)
from tests.owner_link.no_deleted import kept_things
from tests.owner_link.no_exports import manage_sessions_parts
from tests.owner_link.no_folders import folder_parts
from tests.owner_link.no_phone import reply_place_parts
from tests.owner_link.no_search import search_parts
from tests.owner_link.not_safe import safe_mode_parts
from tests.run_history import MAX_RECORD_BYTES
from tests.saved_jobs_kit import NoJobs
from tests.schedule_kit import NO_REPOS
from tests.skill_sources import MADE_UP_SKILL
from tests.watch_kit import NoFindings


def _chat_parts(loop: Loop) -> ChatParts:
    # No lane runs on the tests' link, so there is none to wake.
    held = Held(DayCaps(5_000_000, 10))
    caps = DailyCaps(loop.log, loop.clock, held, lambda: ZoneInfo("UTC"))
    return ChatParts(
        wake_lanes=lambda: None,
        ask_stop=lambda session_id: None,
        day=caps,
        max_record_bytes=MAX_RECORD_BYTES,
    )


def _no_check(checks_dir: Path, work: str) -> Check:
    raise AssertionError(f"a law ran a check of {checks_dir} in {work}")


def check_trying(loop: Loop) -> CheckTrying:
    """Give a try's parts, which no law reaches: no check is in the made-up folder."""
    del loop
    running = CheckRunning(_no_check, Path("made-up-scratch"))
    return CheckTrying(running, CountingIds("try"), "made-up-revision", lambda: None)


def _model_hub(loop: Loop) -> ModelHub:
    # A made-up site with no model on it, so a law's search finds nothing.
    client = MadeUpHub({}).client
    folder = Path("made-up-downloads")
    parts = DownloadParts(client, loop.clock, folder, lambda _: 0)
    return ModelHub(client, ModelDownloads(parts), memory_bytes=0)


async def _no_call(*args: object) -> Never:
    raise AssertionError(f"a law reached a draft's model or store: {args}")


def job_drafting(loop: Loop) -> JobDrafting:
    """Give a draft's parts, which no law reaches: with no zone set, no form drafts."""
    del loop

    def no_models(config: Config) -> ModelSet:
        raise AssertionError("a law built a draft's models")

    return JobDrafting(
        config=_no_call,
        models=no_models,
        caps=_no_call,
        save=_no_call,
        running=CheckRunning(_no_check, Path("made-up-scratch")),
        tools=_no_call,
        ids=CountingIds("draft"),
        code_revision="made-up-revision",
        zone=lambda: None,
    )


def improvement_parts(loop: Loop) -> ImprovementParts:
    """Give the improvement calls' parts on an empty loop in memory.

    Every read answers: no config in use and no candidate. The settings
    file is the checkout's own, which a read only reads; the laws run no
    act. `tests/link/test_improvement.py` builds a made-up bench.
    """

    def read() -> LoopRead:
        return LoopRead(
            rollout=InMemoryRolloutLedger(),
            configs=InMemoryConfigStore(refused_config),
            ledger=None,
            rule_file=REPO_ROOT / ROLLOUT_RULE,
            settings_file=REPO_ROOT / "lamplighter.toml",
            clock=loop.clock,
        )

    return parts_reading(read)


def parts_reading(read: Callable[[], LoopRead | Failure]) -> ImprovementParts:
    """Give the improvement calls' parts on `read`, with a made-up folder of yours.

    For a loop on which no move is made, so none writes the folder.
    """
    folder = OwnFolder(Path("/made-up/own"), Path("/made-up/folder_written"))
    return ImprovementParts(read, folder, CountingIds("loop"), no_try, "1" * 40)


def no_try(out: TextIO, stop_asked: Callable[[], bool]) -> LoopParts | Failure:
    """Refuse to build a try, as on a bench whose settings do not read."""
    del out, stop_asked
    return Failure(
        kind="invalid_input",
        effect="none",
        message="The made-up bench settings do not read.",
        source="bench_settings",
    )


def image_parts(loop: Loop) -> ImageParts:
    """Give the images' parts, with a preparer that opens nothing."""
    return ImageParts(FakeImagePreparer(), loop.blobs)


def file_parts(loop: Loop) -> FileParts:
    """Give the files' parts, with a reader that opens nothing."""
    return FileParts(FAKE_READERS, loop.blobs)


def found_skills(loop: Loop) -> FoundSkills:
    """Give the parts that add a skill, where every link leads to one made-up skill."""
    del loop
    return FoundSkills(FakeSkillSource({}, otherwise=MADE_UP_SKILL))


def site_parts(loop: Loop) -> SiteParts:
    """Give the sites' parts on settings with no sites, and an empty Keychain.

    `tests/link/test_sites.py` builds made-up sites and sign-ins.
    """
    del loop
    secrets = FakeSecrets({})
    return SiteParts((), secrets, SignInsKept(secrets))


def connector_parts(loop: Loop) -> ConnectorParts:
    """Give the connectors' parts on a connectors folder that is not there.

    A list is empty and every act names no server, so none is called.
    `tests/link/test_connectors.py` builds a made-up server.
    """
    del loop
    return no_accounts()


def no_accounts() -> ConnectorParts:
    """Give the connectors' parts of someone who connected nothing."""
    return ConnectorParts(
        "/made-up/own",
        "/made-up/store",
        no_connector_sources(),
        SignInsHeld(_no_brokers),
        {},
        {},
        _nothing_kept,
        _nothing_built,
        lambda: None,
        _no_rules,
        lambda: (),
    )


def no_connector_sources() -> ConnectorSources:
    """Give `app/main.py`'s connector sources, for a folder with no server."""
    limits = FileLimits(16_000, "/made-up/python", "/made-up/server.py")
    return ConnectorSources(_no_brokers, _no_link, limits)


def _no_brokers() -> AbstractAsyncContextManager[FolderBroker]:
    raise AssertionError("A folder with no server signs none in.")


def _no_link(
    server: str,
    transport: ServerTransport,
    sign_in: SignIn,
    hashes: Mapping[str, str],
    confirm: ConfirmRule | None,
) -> ServerLink:
    del transport, sign_in, hashes, confirm
    raise AssertionError(f"A folder with no server calls none, not {server}.")


def _nothing_kept(server: str, read: LiveRead | None) -> None:
    del server, read


async def _no_rules() -> tuple[Rule, ...]:
    return ()


async def _nothing_built() -> None:
    return None


def _memory(loop: Loop) -> MemoryParts:
    return MemoryParts(loop.memory, lambda _text: None, FactUses(loop.log))


def _memory_test(loop: Loop) -> MemoryTestParts:
    # No test runs on this link, so its last result is a file never made.
    del loop
    return MemoryTestParts(Path("/var/empty") / RESULT_FILE, None)


def _secrets(loop: Loop) -> SecretsParts:
    # An empty made-up Keychain: no secret is set, so none is held, and a
    # scan of the store's folder, which has no database here, is refused.
    del loop
    held: dict[str, Held[Secret | None]] = {
        name: Held(None) for name in ("telegram", "heartbeat")
    }
    return SecretsParts(
        keychain=FakeSecrets({}),
        redaction=Redaction((), lambda _store, _name: None),
        keys=held_keys(),
        held=held,
        found={name: SecretRecord(name=name, set=False) for name in SECRET_NAMES},
        folder=Path("/var/empty"),
        checks=no_checks(),
    )


TEST_WIRES: tuple[Callable[[Loop], object], ...] = (
    _chat_parts,
    lambda loop: SessionShelf(),
    folder_parts,
    kept_things,
    # No work folder on the tests' link, so no path of a change is known.
    lambda loop: RunRecordParts(
        effects=loop.ledger, blobs=loop.blobs, undoer=None, summarized_by=frozenset()
    ),
    lambda loop: AttentionSessions(),
    # No lane runs on the tests' link, so work runs at once.
    lambda loop: QuietLanes(workers=lambda: None, working=tuple, clock=loop.clock),
    # No work folder either, so no undo can be worked out.
    lambda loop: UndoParts(
        service=lambda: None,
        own=None,
        shown=ShownPlans(loop.clock),
        own_page_takes=nothing_put_back,
    ),
    # No coding sessions on the tests' link, so no copy.
    lambda loop: LinkCoding(
        copies=lambda: None,
        holders=lambda: None,
        host=lambda: NoCoding("No coding on the tests' link."),
    ),
    # An empty book of labels. A label is written only for a run that
    # ended, which no law's made-up run id names.
    lambda loop: AuditParts(InMemoryLedger(), loop.log, Path("made-up-store")),
    lambda loop: LabelGiving(loop.ledger, CountingIds("label"), "made-up-revision"),
    # A checks folder that is not there, so every check is no_such.
    lambda loop: ChecksParts(Path("made-up-store/checks"), InMemoryLedger()),
    check_trying,
    job_drafting,
    # No jobs, and a store folder with no checks in it.
    lambda loop: JobsParts(
        ledger=loop.jobs,
        saved=NoJobs(),
        folder=Path("made-up-store"),
        repos=NO_REPOS,
        rollout=InMemoryRolloutLedger(),
        changes=NoChanges(),
        findings=NoFindings(),
    ),
    connector_parts,
    improvement_parts,
    site_parts,
    image_parts,
    file_parts,
    found_skills,
    version_on,
    models_on,
    usage_on,
    privacy_on,
    bench_on,
    reply_place_parts,
    safe_mode_parts,
    search_parts,
    no_things,
    artifact_parts,
    sheet_parts,
    file_makers,
    change_parts,
    typing_parts,
    send_parts,
    handed_call_parts,
    came_back_parts,
    manage_sessions_parts,
    _memory,
    _memory_test,
    _secrets,
    # No bench on the tests' link, so the day's report has no audit line.
    lambda loop: DeveloperParts(memory=loop.memory, jobs=loop.jobs, bench=None),
    # The screen off, as a settings file with no `[screen]` table has it.
    lambda loop: ProtectionParts(screen=DEFAULT_SCREEN),
    # No clone to count the tests in, and no runs.
    lambda loop: SelfTestParts(),
    lambda loop: RerunParts(),
    _model_hub,
)


def own_parts_on(loop: Loop) -> OwnParts:
    """Give every capability's parts, built on `loop`'s stores."""
    return OwnParts(wire(loop) for wire in TEST_WIRES)
