"""A run with a browser is offered a reader, whose tools are built for its site."""

import asyncio
import dataclasses
import io
import sys
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import cast

import pytest

from lamplighter.adapters.browser import (
    BrowserSettings,
    BrowserTools,
    Fixture,
    Live,
    ReaderPlace,
    Site,
    Swept,
    browser_opener,
)
from lamplighter.adapters.fake_secrets import FakeSecrets
from lamplighter.adapters.file_ledger import FileLedger
from lamplighter.adapters.in_memory import InMemoryBlobStore
from lamplighter.adapters.system_clock import SystemClock
from lamplighter.app import main as main_module
from lamplighter.app.account_models import HostedClients
from lamplighter.app.app_models import AppModelsParts
from lamplighter.app.built_configs import no_servers_read
from lamplighter.app.chat import ChatParts, listed, run_spec
from lamplighter.app.child_tools import ChildToolsMap, OpenChild, OpenedChild, by_kind
from lamplighter.app.children import session_children
from lamplighter.app.config import Config, load_config
from lamplighter.app.connector_limits import connector_limits
from lamplighter.app.file_sweep import FileSweep
from lamplighter.app.held_secrets import HeldSecrets
from lamplighter.app.levels_said import LevelsSaid
from lamplighter.app.link import LinkWiring
from lamplighter.app.link.wire_connectors import ConnectorSources
from lamplighter.app.link.wire_improvement import LoopBuilt
from lamplighter.app.link.wiring import WIRES
from lamplighter.app.main import (
    config_readers,
    main,
    reader_place,
    reader_tools,
    sweep_before_trials,
    sweep_leftovers,
    trial_parts,
)
from lamplighter.app.memory_probe import ProbeParts
from lamplighter.app.model_downloads import ModelHub
from lamplighter.app.model_keys import KeyChecks, ModelKeys
from lamplighter.app.model_settings import PROVIDERS, ServerPlace
from lamplighter.app.new_version import VersionStart
from lamplighter.app.run_offers import Offers, offers_of
from lamplighter.core import Held, SubRunSettings, none_coming
from lamplighter.core.page_layouts import PageLayouts
from lamplighter.ports import ChildStart, Failure, Secret, ToolResult
from tests.config_kit import put_in_use
from tests.fake_docker import calls, fake_docker
from tests.hub_kit import model_of
from tests.redaction_kit import keychain_with_key
from tests.settings_text import BROWSER, GOOD, with_browser, without_browser
from tests.stub_tools import StubTools
from tests.test_your_servers import OLLAMA
from tests.tooling_kit import tooling_for

SETTINGS = Path(__file__).parents[1] / "lamplighter.toml"
CHILD = "c" + "1" * 24
REVISION = "0" * 40
# Past the highest process id a Mac or Linux gives, so no process has it.
NO_PROCESS = 99_999_999


def read(folder: Path, text: str) -> Config:
    # A folder of its own, as no tool folder may lie in the settings folder.
    path = folder / "settings" / "settings.toml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return load_config(path)


def browser_of(folder: Path) -> BrowserSettings:
    browser = read(folder, with_browser()).browser
    assert browser is not None
    return browser


def start(site: str | None) -> ChildStart:
    return ChildStart(CHILD, "read_pages", 1, {"site": site})


def opened_by(open_child: OpenChild, given: ChildStart) -> OpenedChild | Failure:
    async def run() -> OpenedChild | Failure:
        return await open_child(given)

    return asyncio.run(run())


def test_a_run_is_offered_a_reader_and_its_sites_only_with_a_browser(
    tmp_path: Path,
) -> None:
    browser = browser_of(tmp_path)
    some = SubRunSettings(offered=True)
    assert offers_of(some, None, ()) == Offers(("explore", "research_web"), (), False)
    assert offers_of(some, browser, ()) == Offers(
        ("explore", "research_web", "read_pages"), ("docs", "mail"), False
    )
    assert offers_of(SubRunSettings(offered=False), browser, ()) == Offers(
        (), (), False
    )


def test_the_site_names_are_sorted_whatever_the_order_of_the_file(
    tmp_path: Path,
) -> None:
    turned = BROWSER.replace("[browser.sites.docs]", "[browser.sites.zeta]")
    browser = read(tmp_path, GOOD + turned).browser
    assert browser is not None
    assert [site.name for site in browser.sites] == ["mail", "zeta"]
    offers = offers_of(SubRunSettings(offered=True), browser, ())
    assert offers.site_names == ("mail", "zeta")


def test_a_chat_with_a_browser_lists_a_reader_that_takes_a_site(
    tmp_path: Path,
) -> None:
    plain = read(tmp_path / "plain", GOOD)
    config = read(tmp_path / "browser", with_browser())
    tools = StubTools(SystemClock())
    assert "read_pages" not in listed(tools, plain)
    entry = listed(tools, config)["read_pages"]
    properties = entry.spec.arguments_schema["properties"]
    assert isinstance(properties, dict)
    assert properties["site"] == {
        "type": "string",
        "enum": ["docs", "mail"],
        "description": "The site whose sign-in the reader uses, if any.",
    }


def test_a_chat_spec_carries_the_reader_and_its_browser_is_in_the_config_id(
    tmp_path: Path,
) -> None:
    plain = read(tmp_path / "plain", GOOD)
    config = dataclasses.replace(plain, browser=browser_of(tmp_path / "browser"))
    tooling = tooling_for(plain, StubTools(SystemClock()))(InMemoryBlobStore(1000))
    without = run_spec(plain, tooling, REVISION, kept_here=False)
    spec = run_spec(config, tooling, REVISION, kept_here=False)
    assert (without.sub_runs, without.site_names) == (("explore", "research_web"), ())
    assert spec.sub_runs == ("explore", "research_web", "read_pages")
    assert spec.site_names == ("docs", "mail")
    assert spec.config_id != without.config_id
    assert config.browser is not None
    fewer = dataclasses.replace(config.browser, restarts=1)
    other = run_spec(
        dataclasses.replace(config, browser=fewer), tooling, REVISION, kept_here=False
    )
    assert other.config_id != spec.config_id


def test_each_kind_gets_its_own_builder_and_a_kind_with_none_fails() -> None:
    built: list[str] = []

    async def explorer(given: ChildStart) -> OpenedChild | Failure:
        built.append(given.kind)
        return Failure("unavailable", "none", "made-up", "test")

    open_child = by_kind({"explore": explorer})
    explore = dataclasses.replace(start(None), kind="explore")
    opened_by(open_child, explore)
    said = opened_by(open_child, start(None))
    assert built == ["explore"]
    assert said == Failure(
        "unavailable",
        "none",
        "No tools for a read_pages sub-run are built here.",
        "child_tools",
    )


def test_close_all_lets_go_of_every_child_still_held() -> None:
    closed: list[str] = []

    def builder(start: ChildStart) -> OpenedChild:
        async def close() -> None:
            closed.append(start.child_session_id)

        return OpenedChild(StubTools(SystemClock()), close)

    async def open_child(start: ChildStart) -> OpenedChild:
        return builder(start)

    children = ChildToolsMap(open_child)

    async def run() -> None:
        for child in ("a", "b", "c"):
            await children.open(ChildStart(child, "explore", 1, {}))
        await children.close("b")
        await children.close_all()
        assert closed == ["b", "a", "c"]
        # Nothing is held now, so nothing is let go twice.
        await children.close_all()

    asyncio.run(run())
    assert closed == ["b", "a", "c"]


def test_a_session_with_no_browser_builds_no_reader_and_one_with_it_does(
    tmp_path: Path,
) -> None:
    tools = StubTools(SystemClock())
    without = opened_by(session_children(tools, None), start(None))
    assert isinstance(without, Failure)
    place = reader_place(
        browser_of(tmp_path), FakeSecrets({}), tmp_path / "store", SystemClock()
    )
    opened = opened_by(session_children(tools, reader_tools(place)), start(None))
    assert isinstance(opened, OpenedChild)
    assert isinstance(opened.tools, BrowserTools)


def tool_names(opened: OpenedChild | Failure) -> list[str]:
    assert isinstance(opened, OpenedChild)
    return sorted(entry.spec.name for entry in opened.tools.list_tools())


def test_a_reader_is_built_for_the_site_its_start_names(tmp_path: Path) -> None:
    place = reader_place(
        browser_of(tmp_path), FakeSecrets({}), tmp_path / "store", SystemClock()
    )
    open_reader = reader_tools(place)
    # An open reader may follow links and go back; a signed-in one may not,
    # since a page it opens acts as you.
    assert tool_names(opened_by(open_reader, start(None))) == [
        "browser_back",
        "browser_find",
        "browser_follow",
        "browser_look",
        "browser_open",
        "browser_press",
        "browser_type",
    ]
    assert tool_names(opened_by(open_reader, start("mail"))) == [
        "browser_find",
        "browser_look",
        "browser_open",
        "browser_press",
        "browser_type",
    ]
    said = opened_by(open_reader, start("bank"))
    assert isinstance(said, Failure) and said.kind == "invalid_input"
    assert said.message == "The settings have no site named bank."


def test_each_config_gets_a_reader_of_its_own_sites(tmp_path: Path) -> None:
    place = reader_place(
        browser_of(tmp_path), FakeSecrets({}), tmp_path / "store", SystemClock()
    )
    readers = config_readers(place)
    # A stored config with another browser section is read by its own sites.
    other = BROWSER.replace("[browser.sites.docs]", "[browser.sites.wiki]")
    config = read(tmp_path / "other", GOOD + other)
    reader = readers(config)
    assert reader is not None
    assert tool_names(opened_by(reader, start("wiki"))) != []
    said = opened_by(reader, start("docs"))
    assert isinstance(said, Failure)
    assert said.message == "The settings have no site named docs."
    # A config with no browser gets none, and so does any with no place.
    assert readers(read(tmp_path / "none", GOOD)) is None
    assert config_readers(None)(config) is None


def test_a_readers_site_limits_what_its_open_may_reach(tmp_path: Path) -> None:
    place = reader_place(
        browser_of(tmp_path), FakeSecrets({}), tmp_path / "store", SystemClock()
    )
    opened = opened_by(reader_tools(place), start("docs"))
    assert isinstance(opened, OpenedChild)
    refused = asyncio.run(
        opened.tools.call("browser_open", {"url": "https://other.example/"})
    )
    assert isinstance(refused, ToolResult) and refused.is_error
    assert refused.text == (
        "This reader may open only the addresses of docs: https://docs.example.com."
    )


def test_a_readers_browser_is_its_sites_and_its_guard_lets_through_its_hosts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened: list[tuple[object, str | None]] = []

    def opener(place: ReaderPlace, site: Site | None) -> object:
        opened.append((place.mode, None if site is None else site.name))
        return browser_opener(place, site)

    monkeypatch.setattr(main_module, "browser_opener", opener)
    place = reader_place(
        browser_of(tmp_path), FakeSecrets({}), tmp_path / "store", SystemClock()
    )
    for site in (None, "docs", "mail"):
        opened_by(reader_tools(place), start(site))
    refused = ("203.0.113.7/32",)
    assert opened == [
        (Live(None, refused), None),
        (Live(("docs.example.com",), refused), "docs"),
        (Live(("mail.example.com", "login.example.com"), refused), "mail"),
    ]


def test_every_browser_of_a_process_shares_one_place(tmp_path: Path) -> None:
    browser = browser_of(tmp_path)
    place = reader_place(browser, FakeSecrets({}), tmp_path / "store", SystemClock())
    again = reader_place(browser, FakeSecrets({}), tmp_path / "store", SystemClock())
    # A new token for each process, so the sweep tells two processes of the
    # same id apart.
    assert place.token != again.token
    assert place.log_path("a" * 12) == tmp_path / "store" / "browser" / (
        "a" * 12 + ".jsonl"
    )
    assert place.docker.docker == "/usr/local/bin/docker"
    assert place.settings == browser


def test_the_sweep_says_what_it_could_not_remove(tmp_path: Path) -> None:
    listed_rows = "lamp-b-0123456789ab\t1\tmade-up-token\n"
    docker = fake_docker(
        tmp_path,
        [(["ps"], 0, listed_rows), (["network", "ls"], 0, ""), (["rm"], 1, "")],
    )
    place = dataclasses.replace(
        reader_place(
            browser_of(tmp_path), FakeSecrets({}), tmp_path / "store", SystemClock()
        ),
        docker=docker,
        # The row's process 1 is alive, so the sweep keeps its container
        # unless it is this process's id with another token: a process of
        # the same id that ended. This place is made to be that.
        owner=1,
    )
    errors = io.StringIO()
    sweep_leftovers(place, errors)
    assert ["rm", "-f", "lamp-b-0123456789ab"] in calls(tmp_path)
    assert errors.getvalue() == (
        "The browser's leftovers could not all be removed: lamp-b-0123456789ab."
        " The next start of chat, the service or a bench run tries again.\n"
    )


def test_a_trials_reader_reads_its_pages_logs_to_its_file_and_names_no_site(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened: list[tuple[object, Path, str | None]] = []

    def opener(place: ReaderPlace, site: Site | None) -> object:
        name = None if site is None else site.name
        opened.append((place.mode, place.log_path("a" * 12), name))
        return browser_opener(place, site)

    monkeypatch.setattr(main_module, "browser_opener", opener)
    parts = trial_parts(Secret("anthropic", "made-up-key"), REVISION)
    pages, log = tmp_path / "pages", tmp_path / "harness" / "requests.jsonl"
    browser = browser_of(tmp_path)
    opened_child = opened_by(parts.reader(browser, pages, log), start(None))
    assert isinstance(opened_child, OpenedChild)
    assert isinstance(opened_child.tools, BrowserTools)
    assert opened == [(Fixture(pages), log, None)]


@pytest.mark.parametrize("browser", [True, False])
def test_a_bench_run_sweeps_for_a_config_with_a_browser(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, browser: bool
) -> None:
    # Docker is run with HOME, where the made-up program keeps its notes.
    monkeypatch.setenv("HOME", str(tmp_path))
    docker = fake_docker(
        tmp_path,
        [
            (["ps"], 0, f"lamp-b-0123456789ab\t{NO_PROCESS}\tmade-up-token\n"),
            (["network", "ls"], 0, ""),
            (["rm"], 1, ""),
        ],
    )
    config = read(tmp_path, with_browser() if browser else GOOD)
    if config.browser is not None:
        settings = dataclasses.replace(config.browser, docker=docker.docker)
        config = dataclasses.replace(config, browser=settings)
    errors = io.StringIO()
    asyncio.run(sweep_before_trials(config, errors))
    if not browser:
        assert calls(tmp_path) == []
        return
    assert ["rm", "-f", "lamp-b-0123456789ab"] in calls(tmp_path)
    assert errors.getvalue() == (
        "The browser's leftovers could not all be removed: lamp-b-0123456789ab."
        " The next start of chat, the service or a bench run tries again.\n"
    )


def settings_in(folder: Path, browser: str) -> Path:
    # The repo's own settings, with the store in the test's folder and the
    # browser the test gives, if any.
    path = folder / "lamplighter.toml"
    store = f'dir = "{folder / "store"}"'
    path.write_text(
        without_browser(SETTINGS.read_text()).replace('dir = "~/.lamplighter"', store)
        + browser
    )
    put_in_use(path)
    return path


@pytest.mark.parametrize(
    ("browser", "moves"), [("", ["chat"]), (BROWSER, ["sweep", "chat"])]
)
def test_a_chat_with_a_browser_sweeps_before_it_starts_and_gets_a_reader(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, browser: str, moves: list[str]
) -> None:
    made: list[str] = []
    given: list[tuple[Config, ChatParts]] = []

    async def sweep(*args: object) -> Swept:
        made.append("sweep")
        return Swept((), ())

    def no_chat(
        config: Config, session: object, parts: ChatParts, *rest: object
    ) -> int:
        made.append("chat")
        given.append((config, parts))
        return 0

    monkeypatch.setattr(main_module, "sweep_browsers", sweep)
    monkeypatch.setattr(main_module, "chat", no_chat)
    nothing = (tmp_path / "typed").open("w+")
    monkeypatch.setattr(sys, "stdin", nothing)
    settings = settings_in(tmp_path, browser)
    try:
        assert main(["--config", str(settings), "chat"], keychain_with_key()) == 0
    finally:
        nothing.close()
    assert made == moves
    # The config the chat runs is given a reader only when it has a browser.
    [(config, parts)] = given
    assert (parts.reader(config) is not None) == bool(browser)


@dataclass(frozen=True)
class _MadeUpParts:
    """Stands in for the service's parts, with only the fields the start sets."""

    wiring: LinkWiring | None
    loop_waits: Callable[[], bool]
    held: HeldSecrets
    memory_probe: ProbeParts | None = None
    servers_now: Callable[[], Mapping[str, ServerPlace]] = no_servers_read
    coming: Callable[[], frozenset[str]] = none_coming
    not_fetched: Callable[[], frozenset[str]] = frozenset
    file_sweep: FileSweep | None = None
    page_layouts: PageLayouts | None = None
    levels_said: LevelsSaid = field(default_factory=LevelsSaid)
    name_accounts: Callable[[], Awaitable[tuple[str, ...]]] | None = None
    version: VersionStart | None = None


@pytest.mark.parametrize(
    ("browser", "moves", "keychain"),
    [
        ("", ["parts", "serve"], keychain_with_key()),
        (BROWSER, ["sweep", "parts", "serve"], keychain_with_key()),
        # With no key at all it starts too, and waits for you to add one.
        ("", ["parts", "serve"], FakeSecrets({})),
    ],
)
def test_a_service_with_a_browser_sweeps_before_it_starts_and_gets_a_reader(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    browser: str,
    moves: list[str],
    keychain: FakeSecrets,
) -> None:
    made: list[str] = []
    readers: list[tuple[Config, Callable[[Config], object]]] = []
    served: list[_MadeUpParts] = []

    async def sweep(*args: object) -> Swept:
        made.append("sweep")
        return Swept((), ())

    def no_parts(*args: object) -> _MadeUpParts:
        made.append("parts")
        readers.append(
            cast(tuple[Config, Callable[[Config], object]], (args[0], args[-1]))
        )
        held = HeldSecrets(cast(ModelKeys, args[2]), Held(None), Held(None))
        return _MadeUpParts(None, lambda: False, held)

    def no_serve(config: Config, parts: _MadeUpParts) -> int:
        made.append("serve")
        served.append(parts)
        return 0

    def no_log(*args: object) -> None:
        return None

    def same_mode(mode: int) -> int:
        return 0o022

    def same_parts(parts: object, *rest: object) -> object:
        return parts

    monkeypatch.setattr(main_module, "sweep_browsers", sweep)
    monkeypatch.setattr(main_module, "service_parts", no_parts)
    monkeypatch.setattr(main_module, "serve", no_serve)
    # The made-up parts are no record the screen's jobs could be added to,
    # and those jobs have a test of their own.
    monkeypatch.setattr(main_module, "with_screen_jobs", same_parts)
    # The service's own log and file mode are its start's, not this test's.
    monkeypatch.setattr(main_module, "log_to_file", no_log)
    monkeypatch.setattr(main_module.os, "umask", same_mode)
    home = tmp_path.with_name(f"{tmp_path.name}-home")
    monkeypatch.setenv("HOME", str(home))
    settings = settings_in(tmp_path, browser)
    command = ["--config", str(settings), "service", "run"]
    assert main(command, keychain) == 0
    assert made == moves
    [(config, reader)] = readers
    assert (reader(config) is not None) == bool(browser)
    # The service runs every capability's wire, with the settings it read
    # and the bench's book, and is given what the memory test runs its
    # probes with.
    [given] = served
    assert given.wiring is not None
    assert (given.wiring.settings_file, given.wiring.wires) == (settings, WIRES)
    assert isinstance(given.wiring.bench_ledger, FileLedger)
    assert isinstance(given.memory_probe, ProbeParts)
    # This store never said which commit's settings it uses, so they are new to it.
    assert given.version is not None and not given.version.on_trial
    # And the parts it builds for the improvement calls.
    assert given.wiring.built.find(LoopBuilt) is not None
    # And the connectors', read through the Keychain the service holds.
    connectors = given.wiring.built.get(ConnectorSources)
    assert connectors.limits == connector_limits(load_config(settings))
    # And the sweep of files no chat uses, which the ticks run and a delete
    # tells of its chat's files.
    assert given.file_sweep is given.wiring.built.get(FileSweep)
    # And what checks a key at each provider when you add one.
    checks = given.wiring.built.get(KeyChecks)
    assert set(checks.by_provider) == set(PROVIDERS)
    assert given.wiring.built.find(HostedClients) is not None
    # And what the apps say of their models, which each run goes by.
    assert given.wiring.built.get(AppModelsParts).said is given.levels_said
    # The rollout's wait is read from the same file at each use: switching
    # it on needs no restart.
    assert not given.loop_waits()
    text = settings.read_text()
    settings.write_text(text.replace("wait = false", "wait = true"))
    assert given.loop_waits()
    # And where each model on this Mac is: one you add is found at once.
    assert "added" not in given.servers_now()
    settings.write_text(settings.read_text() + OLLAMA.replace("yours", "added"))
    assert given.servers_now()["added"].base_url == "http://127.0.0.1:11434"
    # A model you download can be chosen, and waited for, while it is on its way.
    assert given.coming() == frozenset()
    hub, repo = given.wiring.built.get(ModelHub), "maker/made-up-GGUF"
    weights = {"made-up-Q4_K_M.gguf": b"made up"}
    assert hub.downloads.begin(model_of(repo, weights, *weights)) is None
    [found] = given.wiring.built.get(AppModelsParts).coming()
    assert Path(found.name).parent == (home / "lamplighter-models" / "downloads" / repo)
    assert given.coming() == {"made-up-Q4_K_M"}
    # Its models ask with the key held now, not the one read at the start.
    asyncio.run(_paid_models_with(given.memory_probe, config, given.held))


async def _paid_models_with(
    probe: ProbeParts, config: Config, held: HeldSecrets
) -> None:
    paid = {entry.name for entry in config.models if entry.local is None}
    assert paid
    models = probe.models(config)
    held.keys["anthropic"].put(None)
    assert not paid & set(models.clients)
    held.keys["anthropic"].put(Secret("anthropic", "made-up-held-key"))
    assert paid <= set(models.clients)
    await models.close()
