"""Reads the settings file."""

import dataclasses
import os
import re
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from lamplighter.adapters.builtin_tools import ToolSettings
from lamplighter.app.code_revision import REPO_ROOT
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
from lamplighter.app.protected import checked_checkout
from lamplighter.core import (
    DEFAULT_SCREEN,
    SCREEN_HOME,
    SCREEN_PORTS,
    ContextSettings,
    MemorySettings,
    PolicySettings,
    Route,
    RunSettings,
    ScreenSettings,
    SubRunSettings,
    check_screen,
    in_protected,
)
from lamplighter.ports import from_plain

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
_RANGES = {
    "shell_max_seconds": (1, 3_600),
    "output_cap_chars": (26_000, 200_000),
    "fetch_max_bytes": (1, 8_388_608),
    "fetch_seconds": (1, 600),
}
_CONTEXT_RANGES = {
    "max_prompt_tokens": (8_000, 1_000_000),
    "keep_recent_permille": (100, 500),
    "result_permille": (50, 500),
    "pinned_user_permille": (0, 250),
    "summary_max_output": (500, 32_000),
    "estimate_bytes_per_token": (1, 4),
    "max_instructions_tokens": (0, 32_000),
    "max_skills_index_tokens": (0, 32_000),
}
_MOST_AFTER_REDUCTION_PERMILLE = 800
# A run that starts more children than this spends its money on reports.
_MOST_SUB_RUNS_PER_RUN = 20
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
    """Where spans go: the trace store's address and the project they go under.

    The address is not checked here. The sink built on it refuses any
    address that is not on this Mac, so one check covers every sink.
    """

    phoenix_url: str
    project: str


@dataclass(frozen=True, slots=True)
class CheckSettings:
    """Where each check that is a script gets a new scratch folder of its own.

    It sits beside the run's scratch folder, never in it, the store or the
    work folder, so no command of a run can write where a check runs.
    """

    scratch_dir: str


@dataclass(frozen=True, slots=True)
class ServiceSettings:
    """What bounds the service in one UTC day: dollars on model calls, and runs.

    Neither is part of the config id: they bound the service, not a run.
    """

    daily_dollars: float
    daily_runs: int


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
    `checkout` the checkout this code runs from, both resolved. With the
    store and the screen's folder they are the protected paths.

    `stored_as` is the id of the stored config this was built from, and
    None for one read from the settings file and your own folder.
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
    sub_runs: SubRunSettings
    screen: ScreenSettings = DEFAULT_SCREEN

    @property
    def protected(self) -> tuple[str, ...]:
        """Give the paths no change may touch and no command may read.

        They are the settings, the checkout, the store, and the screen's
        folder, whose adapters were trained on your results and are as
        private as they are.
        """
        screen_home = os.path.expanduser(SCREEN_HOME)
        return (self.settings_dir, self.checkout, self.store.dir, screen_home)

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
    of its range, an own folder whose files break a rule of `own_context`, or a
    policy section `read_policy` refuses. A wrong settings file is a
    mistake to fix before anything runs.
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
    # The loop's limits are read by `loop try` alone, from this file, and
    # are no part of how a run behaves.
    plain.pop("loop", None)
    sections = from_plain(_Sections, plain)
    check_run(sections.run)
    check_table(models, routes, sections.run.model_max_output)
    check_traces(sections.traces)
    check_memory(sections.memory)
    check_sub_runs(sections.sub_runs)
    check_service(sections.service)
    home = Path.home()
    store = dataclasses.replace(
        sections.store, dir=str(store_folder(sections.store.dir, home))
    )
    tools = tool_settings(sections.tools, home)
    context = context_settings(sections.context, home)
    checks = CheckSettings(
        str(_tool_folder("checks.scratch_dir", sections.checks.scratch_dir, home))
    )
    settings_dir = str(path.resolve().parent)
    checkout = str(checked_checkout(REPO_ROOT))
    check_across(store, tools, context, checks, (settings_dir, checkout))
    on_ladders = {name for route in routes for name in route.models}
    profiles = {
        entry.name: entry.profile for entry in models if entry.name in on_ladders
    }
    own = own_context(
        profiles, sections.run, tools, context, sections.memory, sections.sub_runs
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
        sections.sub_runs,
        screen,
    )


@dataclass(frozen=True, slots=True)
class Place:
    """Where runs happen on this Mac: the settings a stored config leaves out.

    `servers` says where each local model's server is, by the model's
    name. `work_dir`, `scratch_dir` and `shell_path` are the tools' place,
    and `own_dir` your own folder, each filled in as `load_config` fills
    it. `checks` and `service` are as in `Config`: neither is part of a
    stored config. `settings_dir` and `checkout` are as in `Config`.
    `screen_server_dir` is the folder of the screen server's program.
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
    screen_server_dir: str = DEFAULT_SCREEN.server_dir


def read_place(path: Path) -> Place:
    """Read where runs happen from the settings file at `path`, and nothing else.

    Raises ValueError as `load_config` does for the store, the traces, the
    local servers, the tool folders, the command PATH, your own folder's
    path, the checks' scratch folder and the service's daily caps.
    The tables that say how a run behaves are your draft and are not
    read, so a draft whose behaviour does not load stops no run of the
    config in use. A hidden character anywhere in the file still stops
    every run, since the file is checked whole before any part is read.
    The checks across sections need both parts, so the config's own
    reading runs them.
    """
    plain = _settings_plain(path)
    store = from_plain(StoreSettings, plain.get("store"))
    traces = from_plain(TraceSettings, plain.get("traces"))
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
    service = from_plain(ServiceSettings, plain.get("service"))
    check_service(service)
    servers = read_server_places(plain.get("models"))
    check_screen_ports(servers)
    return Place(
        store=dataclasses.replace(store, dir=str(store_folder(store.dir, home))),
        traces=traces,
        servers=servers,
        work_dir=str(work_dir),
        scratch_dir=str(scratch_dir),
        shell_path=shell_path,
        own_dir=str(own_dir),
        checks=CheckSettings(str(checks_dir)),
        service=service,
        settings_dir=str(path.resolve().parent),
        checkout=str(checked_checkout(REPO_ROOT)),
        screen_server_dir=_screen_server_dir(plain.get("screen")),
    )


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


def _settings_plain(path: Path) -> dict[str, Any]:
    with path.open("rb") as file:
        plain: dict[str, Any] = tomllib.load(file)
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
    limits = {
        "run.max_steps": run.max_steps,
        "run.max_seconds": run.max_seconds,
        "run.max_tokens": run.max_tokens,
        "run.max_micro_dollars": run.max_micro_dollars,
        "run.model_max_output": run.model_max_output,
        "run.model_deadline_ms": run.model_deadline_ms,
        "run.cancel_bound_ms": run.cancel_bound_ms,
    }
    for name, value in limits.items():
        if value < 1:
            raise ValueError(f"{name} must be at least 1, not {value}")
    if run.model_retries < 0:
        raise ValueError(f"run.model_retries must not be negative: {run.model_retries}")


def check_service(service: ServiceSettings) -> None:
    """Raise ValueError for a daily cap out of its range."""
    if not 0 < service.daily_dollars <= 100:
        raise ValueError(
            f"service.daily_dollars must be above 0 and at most 100,"
            f" not {service.daily_dollars}"
        )
    if not 1 <= service.daily_runs <= 10_000:
        raise ValueError(
            f"service.daily_runs must be from 1 to 10,000, not {service.daily_runs}"
        )


def check_traces(traces: TraceSettings) -> None:
    """Raise ValueError for an empty address or a project name Phoenix may misread."""
    if not traces.phoenix_url:
        raise ValueError("traces.phoenix_url is empty")
    if _PROJECT.fullmatch(traces.project) is None:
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


def check_sub_runs(sub_runs: SubRunSettings) -> None:
    """Raise ValueError when the most sub-runs of one run is out of its range."""
    if not 0 <= sub_runs.max_per_run <= _MOST_SUB_RUNS_PER_RUN:
        raise ValueError(
            f"sub_runs.max_per_run must be from 0 to {_MOST_SUB_RUNS_PER_RUN}"
        )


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
    protected: tuple[str, str],
) -> None:
    """Raise ValueError for settings of two sections that do not fit together.

    No two of the store, the two tool folders, the checks' scratch folder
    and your own folder may be the same, or one inside another: a tool or
    a check can write in its folders, and nothing either can write may lie
    in another of them. `protected` is the settings file's folder and the
    checkout, and no folder a tool or a check writes in may be either of
    them, hold one or lie in one. They are compared as the policy compares
    a path, without case.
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


def _check_protected(folders: dict[str, Path], protected: tuple[str, str]) -> None:
    named = dict(
        zip(("the settings file's folder", "the checkout"), protected, strict=True)
    )
    for name in ("tools.work_dir", "tools.scratch_dir", "checks.scratch_dir"):
        folder = str(folders[name])
        for other, place in named.items():
            if in_protected(folder, "/", (place,)):
                raise ValueError(f"{name} is {other} or inside it")
            if in_protected(place, "/", (folder,)):
                raise ValueError(f"{other} is inside {name}")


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
