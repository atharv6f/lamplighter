"""Reads the settings file."""

import dataclasses
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, cast

from lamplighter.adapters.browser import BrowserSettings
from lamplighter.adapters.builtin_tools import ToolSettings
from lamplighter.app.bench_settings import load_bench_settings
from lamplighter.app.browser_settings import (
    BrowserPlace,
    check_browser_cap,
    read_browser,
    read_browser_place,
)
from lamplighter.app.code_place import CODE, VERSIONS_FOLDER
from lamplighter.app.code_settings import CodeSettings, read_code
from lamplighter.app.hidden_text import hidden_in
from lamplighter.app.model_settings import (
    ModelEntry,
    ServerPlace,
    check_table,
    read_models,
    read_routes,
    read_server_places,
)
from lamplighter.app.own_context import OwnContext, own_context
from lamplighter.app.policy_settings import read_policy
from lamplighter.app.run_offers import offers_of
from lamplighter.app.settings_file import read_settings
from lamplighter.core import (
    DEFAULT_SCREEN,
    SCREEN_HOME,
    SCREEN_PORTS,
    ContextSettings,
    DayCaps,
    MemorySettings,
    PolicySettings,
    Route,
    RunLimits,
    RunSettings,
    ScreenSettings,
    SubRunSettings,
    check_screen,
    in_protected,
)
from lamplighter.ports import Failure, JsonValue, from_plain

# Folders a sync tool may copy while SQLite has the file open, which can
# damage it. The first two are the folders iCloud's "Desktop and Documents"
# option syncs. The last two hold iCloud Drive and other sync tools' folders.
_SYNCED_IN_HOME = ("Documents", "Desktop")
_SYNCED_ANYWHERE = ("/Library/Mobile Documents/", "/Library/CloudStorage/")
# The largest text a tool can give is 8,388,608 bytes read in, which as
# outside text and saved as JSON stays under this. It must fit in one blob.
_LEAST_BLOB_BYTES = 26_214_400
# A saved result must fit in one record. The worst text is outside text of
# control characters: each is seven bytes once wrapped and saved as JSON,
# and a character outside ASCII is at most four.
_RECORD_BYTES_PER_CAP_CHAR = 8
_RECORD_ROOM = 65_536
# Small letters only: Phoenix reads some words with capitals in an address
# as one of its own ids, and then never finds the project.
_PROJECT = re.compile(r"[a-z][a-z0-9_-]{0,63}")
# The service's instances: yours, and the trial that tests run on. A free
# name would need rules against the names of the other launchd agents, for
# a use nobody has.
type Instance = Literal["main", "trial"]
INSTANCES: tuple[Instance, ...] = ("main", "trial")
# How you call the trial's commands, from any folder: its settings are in
# the service clone it shares with yours.
_TRIAL_COMMAND = "lamplighter --config ~/lamplighter-service/trial.toml"
_RANGES = {
    "shell_max_seconds": (1, 3_600),
    "output_cap_chars": (26_000, 200_000),
    "fetch_max_bytes": (1, 8_388_608),
    "fetch_seconds": (1, 600),
}
# The highest limits the `[service]` table takes, so a slip of the keyboard is
# told and not kept. The most seconds are a week.
MOST_DOLLARS = 10_000
MOST_COUNTS = {"daily_runs": 10_000, "run_seconds": 604_800, "run_steps": 10_000}
_CONTEXT_RANGES = {
    # Under the least, the built-in tools' own texts would not fit even at the
    # smallest estimate of their size.
    "max_prompt_tokens": (12_000, 1_000_000),
    "keep_recent_permille": (100, 500),
    "result_permille": (50, 500),
    "pinned_user_permille": (0, 250),
    "summary_max_output": (500, 32_000),
    "estimate_bytes_per_token": (1, 4),
    "max_instructions_tokens": (0, 32_000),
    "max_skills_index_tokens": (0, 32_000),
}
_MOST_AFTER_REDUCTION_PERMILLE = 800
# At 1 byte a token, the memory index's lead and last line take about 450,
# so the least budget always leaves them room.
_MEMORY_RANGES = {
    "max_index_tokens": (500, 8_000),
    "recall_max": (1, 20),
    "max_per_run": (1, 50),
}


@dataclass(frozen=True, slots=True)
class StoreSettings:
    """Where the saved state lives and how large one saved value may be.

    `dir` is an absolute path once the file is read. It must not be in a
    folder that a sync tool copies. No check can find every such folder, so
    this rule also stands beside the setting in the settings file.
    """

    dir: str
    max_record_bytes: int
    max_blob_bytes: int


@dataclass(frozen=True, slots=True)
class TraceSettings:
    """Where spans go: the trace store's address, and one project for all of them.

    With no project each folder of chats is a project of its own there.

    The address is not checked here. The sink built on it refuses any
    address that is not on this Mac, so one check covers every sink.
    """

    phoenix_url: str
    project: str | None = None


@dataclass(frozen=True, slots=True)
class CheckSettings:
    """Where each check that is a script gets a new scratch folder of its own.

    It sits beside the run's scratch folder, never in it, the store or the
    work folder, so no command of a run can write where a check runs.
    """

    scratch_dir: str


@dataclass(frozen=True, slots=True)
class ServiceSettings:
    """What you allow in one day and in one run, and which instance it is.

    Each limit is None until you set it: dollars on model calls and runs
    started, for a day, and dollars, seconds and model calls, for a run.
    `instance` is `main`, yours, or `trial`, a second service with its own
    store, bot and launchd agent, for tests on this Mac. None of this is
    part of the config id: it bounds where and how much the service runs,
    not what a run does.
    """

    daily_dollars: float | None = None
    daily_runs: int | None = None
    run_dollars: float | None = None
    run_seconds: int | None = None
    run_steps: int | None = None
    instance: Instance = "main"

    @property
    def day_caps(self) -> DayCaps:
        """The day's caps, the dollars in millionths of one."""
        return DayCaps(_micro_dollars(self.daily_dollars), self.daily_runs)

    @property
    def run_limits(self) -> RunLimits:
        """What stops one run, the dollars in millionths of one."""
        return RunLimits(
            steps=self.run_steps,
            seconds=self.run_seconds,
            micro_dollars=_micro_dollars(self.run_dollars),
        )


def _micro_dollars(dollars: float | None) -> int | None:
    return None if dollars is None else round(dollars * 1_000_000)


@dataclass(frozen=True, slots=True)
class _Sections:
    """The settings file's sections that are tables of their own."""

    store: StoreSettings
    run: RunSettings
    tools: ToolSettings
    traces: TraceSettings
    context: ContextSettings
    memory: MemorySettings
    checks: CheckSettings
    service: ServiceSettings
    sub_runs: SubRunSettings


@dataclass(frozen=True, slots=True)
class Config:
    """Everything the settings file holds, and what your own folder gives.

    `models` and `routes` are in the order of the file. The first route
    whose `when` holds is a run's, and only the last route holds always.
    `own` is what your own folder held when the file was read, checked
    against every model's limit. `policy` is the safety policy, its rules
    in the order of the file. `memory` is the memory settings, whether
    memory is on or off. `sub_runs` says how many sub-runs a run may start.
    `screen` is the screen that reads tainting results, on or off.

    `settings_dir` is the folder of the settings file that was read, and
    `checkout` the checkout this code runs from, both resolved.
    `bench_dir` is the bench's folder, as the checkout's bench settings
    name it. With the store, your own folder and the screen's folder they
    are the protected paths.

    `stored_as` is the id of the stored config this was built from, and
    None for one read from the settings file and your own folder.
    `browser` is the browser's section, or None for a settings file with
    none, which offers no page reader.

    `code` is where coding runs and the repositories it may copy, None
    when the settings have no `[code]`. Like `checks`, it is a place
    setting and not part of a stored config.
    """

    models: tuple[ModelEntry, ...]
    routes: tuple[Route, ...]
    store: StoreSettings
    run: RunSettings
    tools: ToolSettings
    traces: TraceSettings
    context: ContextSettings
    own: OwnContext
    policy: PolicySettings
    memory: MemorySettings
    settings_dir: str
    checkout: str
    checks: CheckSettings
    service: ServiceSettings
    stored_as: str | None
    browser: BrowserSettings | None
    sub_runs: SubRunSettings
    code: CodeSettings | None
    bench_dir: str
    screen: ScreenSettings = DEFAULT_SCREEN

    @property
    def protected(self) -> tuple[str, ...]:
        """Give the paths no change may touch and no command may read.

        They are the settings, the checkout, the store, the folder that may
        hold a copy of it while a new version starts, the screen's folder,
        whose adapters were trained on your results and are as private as
        they are, your own folder and the bench's. A run that wrote a skill
        into your folder would promote itself, past the gate, and one that
        read the bench's folder would see the held-out results the gate is
        measured on.
        """
        screen_home = os.path.expanduser(SCREEN_HOME)
        return (
            self.settings_dir,
            self.checkout,
            self.store.dir,
            os.path.expanduser(VERSIONS_FOLDER),
            screen_home,
            self.context.own_dir,
            self.bench_dir,
        )

    def starts_here(self, own_model: str | None) -> bool:
        """Say whether a run is set to start on a model on this Mac.

        It starts on `own_model`, the one you set for its chat or its job, when
        these settings name it, and else on your main model.
        """
        named = next((each for each in self.models if each.name == own_model), None)
        return (named or self.default_model()).profile.stays_on_mac

    def default_model(self) -> ModelEntry:
        """Give the model an ordinary run starts on: the first of the default route."""
        first = self.routes[-1].models[0]
        return next(entry for entry in self.models if entry.name == first)


def load_config(path: Path) -> Config:
    """Read the settings file at `path`.

    Raises ValueError when the file has a missing, extra or wrongly typed
    setting, a run or tool setting out of its range, a trace setting that
    is empty or badly formed, a folder that is not allowed, a model or
    route that breaks a rule of the table, a context or memory setting out
    of its range, an own folder whose files break a rule of `own_context`, a
    policy section `read_policy` refuses, or a browser section that
    `read_browser` refuses or whose result cap is over the tools' cap. A
    wrong settings file is a mistake to fix before anything runs.
    """
    plain = _settings_plain(path)
    if "model" in plain or "prices" in plain:
        raise ValueError(
            "the settings now list models under [[models]] and routes under [[routes]]"
        )
    model_tables = plain.pop("models", None)
    check_screen_ports(read_server_places(model_tables))
    models = read_models(model_tables)
    routes = read_routes(plain.pop("routes", None))
    screen = read_screen(plain.pop("screen", None))
    if "policy" not in plain:
        raise ValueError("policy: the section is missing")
    policy = read_policy(plain.pop("policy"))
    browser = _browser_of(plain.pop("browser", None))
    # The loop's limits are read by `loop try` alone, from this file, and
    # are no part of how a run behaves.
    plain.pop("loop", None)
    code_table = plain.pop("code", None)
    if "service" in plain:
        plain["service"] = service_table(plain["service"])
    if "run" in plain:
        plain["run"] = with_unset(RunSettings, plain["run"])
    if "traces" in plain:
        plain["traces"] = with_unset(TraceSettings, plain["traces"])
    sections = from_plain(_Sections, plain)
    check_run(sections.run)
    check_table(models, routes, sections.run.model_max_output)
    check_traces(sections.traces)
    check_memory(sections.memory)
    check_service(sections.service)
    home = Path.home()
    store = dataclasses.replace(
        sections.store, dir=str(store_folder(sections.store.dir, home))
    )
    tools = tool_settings(sections.tools, home)
    if browser is not None:
        check_browser_cap(browser, tools.output_cap_chars)
    context = context_settings(sections.context, home)
    checks = CheckSettings(
        str(_tool_folder("checks.scratch_dir", sections.checks.scratch_dir, home))
    )
    settings_dir = str(path.resolve().parent)
    checkout = str(CODE.protected_root())
    bench_dir = _bench_folder(home)
    check_across(store, tools, context, checks, (settings_dir, checkout, bench_dir))
    apart = _code_apart(store.dir, tools.work_dir, tools.scratch_dir, checks)
    protected = _code_protected(settings_dir, checkout, context.own_dir, bench_dir)
    code = read_code(code_table, home, apart, protected)
    on_ladders = {name for route in routes for name in route.models}
    profiles = {
        entry.name: entry.profile for entry in models if entry.name in on_ladders
    }
    own = own_context(
        profiles,
        sections.run,
        tools,
        context,
        sections.memory,
        offers_of(sections.sub_runs, browser, models),
    )
    return Config(
        models,
        routes,
        store,
        sections.run,
        tools,
        sections.traces,
        context,
        own,
        policy,
        sections.memory,
        settings_dir,
        checkout,
        checks,
        sections.service,
        None,
        browser,
        sections.sub_runs,
        code,
        bench_dir,
        screen,
    )


def _browser_of(table: object) -> BrowserSettings | None:
    return None if table is None else read_browser(table)


@dataclass(frozen=True, slots=True)
class Place:
    """Where runs happen on this Mac: the settings a stored config leaves out.

    `servers` says where each local model's server is, by the model's
    name. `work_dir`, `scratch_dir` and `shell_path` are the tools' place,
    and `own_dir` your own folder, each filled in as `load_config` fills
    it. `checks`, `service` and `code` are as in `Config`: none is part
    of a stored config. `settings_dir`, `checkout` and `bench_dir` are as in
    `Config`.
    `browser` is where the browser's programs are, or None for a settings
    file with no browser. `screen_server_dir` is the folder of the screen
    server's program.
    """

    store: StoreSettings
    traces: TraceSettings
    servers: Mapping[str, ServerPlace]
    work_dir: str
    scratch_dir: str
    shell_path: str
    own_dir: str
    checks: CheckSettings
    service: ServiceSettings
    settings_dir: str
    checkout: str
    code: CodeSettings | None
    browser: BrowserPlace | None
    bench_dir: str
    screen_server_dir: str = DEFAULT_SCREEN.server_dir


def read_place(path: Path) -> Place:
    """Read where runs happen from the settings file at `path`, and nothing else.

    Raises ValueError as `load_config` does for the store, the traces, the
    local servers, the tool folders, the command PATH, your own folder's
    path, the checks' scratch folder, the service's daily caps, `[code]`
    and where the browser's programs are.
    The tables that say how a run behaves are your draft and are not
    read, so a draft whose behaviour does not load stops no run of the
    config in use. A hidden character anywhere in the file still stops
    every run, since the file is checked whole before any part is read.
    The checks across sections need both parts, so the config's own
    reading runs them.
    """
    plain = _settings_plain(path)
    store = from_plain(StoreSettings, plain.get("store"))
    traces = from_plain(TraceSettings, with_unset(TraceSettings, plain.get("traces")))
    check_traces(traces)
    home = Path.home()
    shell_path = _place_text(plain, "tools", "shell_path")
    _check_shell_path(shell_path)
    work_dir = _tool_folder(
        "tools.work_dir", _place_text(plain, "tools", "work_dir"), home
    )
    scratch_dir = _tool_folder(
        "tools.scratch_dir", _place_text(plain, "tools", "scratch_dir"), home
    )
    own_dir = _absolute(
        "context.own_dir", _place_text(plain, "context", "own_dir"), home
    )
    checks_dir = _tool_folder(
        "checks.scratch_dir", _place_text(plain, "checks", "scratch_dir"), home
    )
    service = from_plain(ServiceSettings, service_table(plain.get("service")))
    check_service(service)
    servers = read_server_places(plain.get("models"))
    check_screen_ports(servers)
    store = dataclasses.replace(store, dir=str(store_folder(store.dir, home)))
    checks = CheckSettings(str(checks_dir))
    apart = _code_apart(store.dir, str(work_dir), str(scratch_dir), checks)
    settings_dir = str(path.resolve().parent)
    checkout = str(CODE.protected_root())
    bench_dir = _bench_folder(home)
    protected = _code_protected(settings_dir, checkout, str(own_dir), bench_dir)
    return Place(
        store=store,
        traces=traces,
        servers=servers,
        work_dir=str(work_dir),
        scratch_dir=str(scratch_dir),
        shell_path=shell_path,
        own_dir=str(own_dir),
        checks=checks,
        service=service,
        settings_dir=settings_dir,
        checkout=checkout,
        code=read_code(plain.get("code"), home, apart, protected),
        browser=_browser_place_of(plain.get("browser")),
        bench_dir=bench_dir,
        screen_server_dir=_screen_server_dir(plain.get("screen")),
    )


def servers_now(path: Path) -> Mapping[str, ServerPlace]:
    """Give where the settings file at `path` says each local model is now.

    A file you are part way through editing may not read, and then none is
    given.
    """
    try:
        return read_server_places(_settings_plain(path).get("models"))
    except (OSError, ValueError):
        return {}


def with_servers(place: Place, now: Mapping[str, ServerPlace]) -> Place:
    """Give the place with where each local model is now.

    A model that `now` does not name stays where `place` says.
    """
    return dataclasses.replace(place, servers={**place.servers, **now})


def read_screen(table: object) -> ScreenSettings:
    """Read the `[screen]` table, whose missing fields take the defaults.

    Raises ValueError, naming the field, for a field the table does not
    have, one of the wrong type, one out of its range, or a screen turned
    on with its placeholders. No table reads as the defaults: off.
    """
    if table is None:
        return DEFAULT_SCREEN
    if not isinstance(table, dict):
        raise ValueError("screen must be a table")
    fields = cast(dict[str, object], table)
    known = {field.name for field in dataclasses.fields(ScreenSettings)}
    unknown = sorted(set(fields) - known)
    if unknown:
        raise ValueError(f"screen.{unknown[0]} is not a setting of the screen")
    for name, value in fields.items():
        default = getattr(DEFAULT_SCREEN, name)
        # bool is a kind of int in Python, and must not pass as one.
        if type(value) is not type(default):
            raise ValueError(f"screen.{name} must be a {type(default).__name__}")
    screen = dataclasses.replace(DEFAULT_SCREEN, **cast(dict[str, Any], fields))
    check_screen(screen)
    return screen


def check_screen_ports(servers: Mapping[str, ServerPlace]) -> None:
    """Raise ValueError for a local model whose server would take a screen's port.

    The screen's servers use fixed ports, and two servers cannot share one.
    """
    for name, place in servers.items():
        port = _port_of(place.base_url)
        if port in SCREEN_PORTS:
            raise ValueError(
                f"model {name}'s base_url uses port {port}, which the screen's"
                f" servers use: ports {SCREEN_PORTS[0]} to {SCREEN_PORTS[-1]}"
            )


def _port_of(base_url: str) -> int | None:
    # A local model's address is http://127.0.0.1:<port>, which its own
    # reader has checked.
    _, _, rest = base_url.rpartition(":")
    digits = rest.rstrip("/")
    return int(digits) if digits.isdigit() else None


def _screen_server_dir(table: object) -> str:
    # Only the place part of `[screen]`: the rest is your draft, and a draft
    # that does not load stops no run of a stored config.
    if not isinstance(table, dict):
        return DEFAULT_SCREEN.server_dir
    folder = cast(dict[str, object], table).get("server_dir", DEFAULT_SCREEN.server_dir)
    if not isinstance(folder, str):
        raise ValueError("screen.server_dir must be a str")
    check_screen(dataclasses.replace(DEFAULT_SCREEN, server_dir=folder))
    return folder


def _browser_place_of(table: object) -> BrowserPlace | None:
    return None if table is None else read_browser_place(table)


def _settings_plain(path: Path) -> dict[str, Any]:
    plain = read_settings(path)
    hidden = hidden_in(plain, "the settings")
    if hidden is not None:
        raise ValueError(hidden)
    return plain


def _place_text(plain: dict[str, Any], section: str, key: str) -> str:
    table: object = plain.get(section)
    value = cast(dict[str, object], table).get(key) if isinstance(table, dict) else None
    if not isinstance(value, str):
        raise ValueError(f"{section}.{key} must be a text")
    return value


def check_run(run: RunSettings) -> None:
    """Raise ValueError for a run setting no run could keep to."""
    if not run.system.strip():
        raise ValueError("run.system is empty")
    numbers = {
        "run.max_steps": run.max_steps,
        "run.max_seconds": run.max_seconds,
        "run.max_tokens": run.max_tokens,
        "run.max_micro_dollars": run.max_micro_dollars,
        "run.model_max_output": run.model_max_output,
        "run.model_deadline_ms": run.model_deadline_ms,
        "run.cancel_bound_ms": run.cancel_bound_ms,
    }
    for name, value in numbers.items():
        if value is not None and value < 1:
            raise ValueError(f"{name} must be at least 1, not {value}")
    if run.model_retries < 0:
        raise ValueError(f"run.model_retries must not be negative: {run.model_retries}")
    if not 1 <= run.ladder_share_permille <= 1_000:
        raise ValueError(
            "run.ladder_share_permille must be from 1 to 1,000, not"
            f" {run.ladder_share_permille}"
        )


def check_service(service: ServiceSettings) -> None:
    """Raise ValueError for a limit out of its range. One left out is no limit."""
    for name in ("daily_dollars", "run_dollars"):
        dollars = getattr(service, name)
        if dollars is not None and not 0 < dollars <= MOST_DOLLARS:
            raise ValueError(
                f"service.{name} must be above 0 and at most {MOST_DOLLARS:,},"
                f" not {dollars}"
            )
    for name, most in MOST_COUNTS.items():
        count = getattr(service, name)
        if count is not None and not 1 <= count <= most:
            raise ValueError(f"service.{name} must be from 1 to {most:,}, not {count}")


def with_unset(record_type: type, table: JsonValue) -> JsonValue:
    """Give a settings table with None under each field it leaves out that may be None.

    `from_plain` wants every field named, so that a mistyped key is told. A
    table may leave out a limit, which means no limit, and the one project
    of `[traces]`, which means a project for each folder.
    """
    if not isinstance(table, dict):
        return table
    unset = {f.name: None for f in dataclasses.fields(record_type) if f.default is None}
    return {**unset, **table}


def service_table(service: JsonValue) -> JsonValue:
    """Give the `[service]` table with its instance, `main` when it is not given.

    Each limit it leaves out is None. Raises ValueError for an instance that is
    neither `main` nor `trial`. Anything else in the table is left for
    `from_plain` to judge.
    """
    if not isinstance(service, dict):
        return service
    instance = service.get("instance", "main")
    if instance not in INSTANCES:
        raise ValueError("[service] instance must be main or trial.")
    return with_unset(ServiceSettings, {**service, "instance": instance})


def command_of(instance: Instance) -> str:
    """Give how you call an instance's commands, for a line that says what to type.

    A line that named only `lamplighter` would act on your instance, so
    the trial's lines name its settings.
    """
    return "lamplighter" if instance == "main" else _TRIAL_COMMAND


def check_traces(traces: TraceSettings) -> None:
    """Raise ValueError for an empty address or a project name Phoenix may misread."""
    if not traces.phoenix_url:
        raise ValueError("traces.phoenix_url is empty")
    if traces.project is not None and _PROJECT.fullmatch(traces.project) is None:
        raise ValueError(
            "traces.project must be 1 to 64 of a-z, 0-9, - and _, with a letter"
            f" first, not {traces.project!r}"
        )


def check_memory(memory: MemorySettings) -> None:
    """Raise ValueError for a memory setting out of its range."""
    for name, (least, most) in _MEMORY_RANGES.items():
        value = getattr(memory, name)
        if not least <= value <= most:
            raise ValueError(f"memory.{name} must be from {least} to {most}: {value}")


def store_folder(setting: str, home: Path) -> Path:
    """Give the absolute store folder a setting names, or raise ValueError.

    A setting starts with ~/ for the home folder, or is an absolute path.
    """
    if setting == "~" or setting.startswith("~/"):
        folder = home / setting[2:]
    elif Path(setting).is_absolute():
        folder = Path(setting)
    else:
        raise ValueError(f"store.dir must start with ~/ or /, not {setting!r}")
    real = folder.resolve()
    for name in _SYNCED_IN_HOME:
        if real.is_relative_to((home / name).resolve()):
            raise ValueError(f"store.dir is inside ~/{name}, which iCloud may sync")
    if any(part in f"{real}/" for part in _SYNCED_ANYWHERE):
        raise ValueError("store.dir is inside a folder that a sync tool copies")
    return real


def tool_settings(tools: ToolSettings, home: Path) -> ToolSettings:
    """Give the tool settings with `~` filled in, or raise ValueError.

    The folders are not resolved: the chat's start refuses one that is
    reached through a link, so the settings must name the real place.
    """
    check_tool_ranges(tools)
    _check_shell_path(tools.shell_path)
    return dataclasses.replace(
        tools,
        work_dir=str(_tool_folder("tools.work_dir", tools.work_dir, home)),
        scratch_dir=str(_tool_folder("tools.scratch_dir", tools.scratch_dir, home)),
    )


def check_tool_ranges(tools: ToolSettings) -> None:
    """Raise ValueError for a tool setting out of its range. Folders are not read."""
    for name, (least, most) in _RANGES.items():
        value = getattr(tools, name)
        if not least <= value <= most:
            raise ValueError(f"tools.{name} must be from {least} to {most}: {value}")
    if not 1 <= tools.shell_default_seconds <= tools.shell_max_seconds:
        raise ValueError(
            "tools.shell_default_seconds must be from 1 to tools.shell_max_seconds,"
            f" not {tools.shell_default_seconds}"
        )


def context_settings(context: ContextSettings, home: Path) -> ContextSettings:
    """Give the context settings with `~` filled in, or raise ValueError.

    Your own folder is not resolved: it is opened without following a
    link, so the settings must name the real place.
    """
    check_context_ranges(context)
    own_dir = _absolute("context.own_dir", context.own_dir, home)
    return dataclasses.replace(context, own_dir=str(own_dir))


def check_context_ranges(context: ContextSettings) -> None:
    """Raise ValueError for a context setting out of its range. own_dir is not read."""
    for name, (least, most) in _CONTEXT_RANGES.items():
        value = getattr(context, name)
        if not least <= value <= most:
            raise ValueError(f"context.{name} must be from {least} to {most}: {value}")
    after = context.after_reduction_permille
    if not context.keep_recent_permille < after <= _MOST_AFTER_REDUCTION_PERMILLE:
        raise ValueError(
            "context.after_reduction_permille must be above"
            " context.keep_recent_permille and at most"
            f" {_MOST_AFTER_REDUCTION_PERMILLE}: {after}"
        )


def check_across(
    store: StoreSettings,
    tools: ToolSettings,
    context: ContextSettings,
    checks: CheckSettings,
    protected: tuple[str, str, str],
) -> None:
    """Raise ValueError for settings of two sections that do not fit together.

    No two of the store, the two tool folders, the checks' scratch folder
    and your own folder may be the same, or one inside another: a tool or
    a check can write in its folders, and nothing either can write may lie
    in another of them. `protected` is the settings file's folder, the
    checkout and the bench's folder, and no folder a tool or a check writes
    in may be one of them, hold one or lie in one. They are compared as the
    policy compares a path, without case.
    """
    folders = {
        "store.dir": Path(store.dir).resolve(),
        "tools.work_dir": Path(tools.work_dir).resolve(),
        "tools.scratch_dir": Path(tools.scratch_dir).resolve(),
        "checks.scratch_dir": Path(checks.scratch_dir).resolve(),
        "context.own_dir": Path(context.own_dir).resolve(),
    }
    for name, folder in folders.items():
        for other, place in folders.items():
            if name != other and folder.is_relative_to(place):
                raise ValueError(f"{name} is {other} or inside it")
    _check_protected(folders, protected)
    if store.max_blob_bytes < _LEAST_BLOB_BYTES:
        raise ValueError(
            f"store.max_blob_bytes must be at least {_LEAST_BLOB_BYTES}, so the"
            " largest tool result fits in a blob"
        )
    least = _RECORD_BYTES_PER_CAP_CHAR * tools.output_cap_chars + _RECORD_ROOM
    if store.max_record_bytes < least:
        raise ValueError(
            f"store.max_record_bytes must be at least {least}: 8 times"
            " tools.output_cap_chars, and 65,536"
        )


def _code_apart(
    store_dir: str, work_dir: str, scratch_dir: str, checks: CheckSettings
) -> dict[str, str]:
    # A command of a run may write in a tool folder or a check's, so no
    # copy or source may lie in one, and none of them in `code.dir`.
    return {
        "store.dir": store_dir,
        "tools.work_dir": work_dir,
        "tools.scratch_dir": scratch_dir,
        "checks.scratch_dir": checks.scratch_dir,
    }


def _code_protected(
    settings_dir: str, checkout: str, own_dir: str, bench_dir: str
) -> dict[str, str]:
    return {
        "the settings file's folder": settings_dir,
        "the checkout": checkout,
        "context.own_dir": own_dir,
        "the bench's folder": bench_dir,
    }


def _check_protected(folders: dict[str, Path], protected: tuple[str, str, str]) -> None:
    names = ("the settings file's folder", "the checkout", "the bench's folder")
    named = dict(zip(names, protected, strict=True))
    for name in ("tools.work_dir", "tools.scratch_dir", "checks.scratch_dir"):
        folder = str(folders[name])
        for other, place in named.items():
            if in_protected(folder, "/", (place,)):
                raise ValueError(f"{name} is {other} or inside it")
            if in_protected(place, "/", (folder,)):
                raise ValueError(f"{other} is inside {name}")


def _bench_folder(home: Path) -> str:
    """Give the bench's folder, as the checkout's bench settings name it.

    Raises ValueError when those settings do not load, so a broken
    `bench/bench.toml` stops a chat and the service too: without it, the
    folder that holds the gate's results could not be protected.
    """
    bench = load_bench_settings(CODE.files / "bench" / "bench.toml", home)
    if isinstance(bench, Failure):
        raise ValueError(bench.message)
    return str(Path(bench.dir).resolve())


def _check_shell_path(shell_path: str) -> None:
    parts = shell_path.split(":")
    if not shell_path or not all(Path(part).is_absolute() for part in parts):
        raise ValueError("every part of tools.shell_path must be an absolute path")


def _tool_folder(name: str, setting: str, home: Path) -> Path:
    folder = _absolute(name, setting, home)
    # A command may change anything in a tool folder, so one that holds the
    # home folder would put all of it in reach.
    if home.is_relative_to(folder):
        raise ValueError(f"{name} must not be {folder}, which holds the home folder")
    return folder


def _absolute(name: str, setting: str, home: Path) -> Path:
    if setting == "~" or setting.startswith("~/"):
        return home / setting[2:]
    if Path(setting).is_absolute():
        return Path(setting)
    raise ValueError(f"{name} must start with ~/ or /, not {setting!r}")
