"""A config as one stored record: what decides how a run behaves, and its checks.

The record is plain JSON with five keys. `settings` holds each behaviour
table of the settings file in the form the file writes it, read and
checked by the same readers as the file, less the fields that say where a
run happens. The browser's table is there only for a config that has
one, and the `[sub_runs]` and `[screen]` tables only when they are not
the default, so a record made before any of them existed keeps its id.
The other three hold the texts of your own folder. The id of a record is
the SHA-256 of its canonical JSON, so the same behaviour gives the same
id on any machine.
"""

import asyncio
import dataclasses
import hashlib
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from lamplighter.adapters.browser import BrowserSettings
from lamplighter.adapters.builtin_tools import ToolSettings, builtin_entries
from lamplighter.app.browser_settings import (
    browser_table,
    check_browser_cap,
    read_browser_behaviour,
    with_place,
)
from lamplighter.app.config import (
    Config,
    Place,
    check_across,
    check_context_ranges,
    check_memory,
    check_run,
    check_tool_ranges,
    load_config,
    with_unset,
)
from lamplighter.app.hidden_text import hidden_in
from lamplighter.app.model_settings import (
    API,
    APP,
    CHAT_COMPLETIONS,
    PROVIDERS,
    ModelEntry,
    YourServer,
    check_table,
    read_model_behaviour,
    read_routes,
    sees_unless_said,
    thinking_fields,
    with_server_place,
)
from lamplighter.app.own_context import OwnContext, checked_own
from lamplighter.app.own_files import (
    INSTRUCTIONS,
    MOST_REFERENCES,
    MOST_TOOL_DESCRIPTION_CHARS,
    REFERENCES,
    SHARED_FILE,
    SKILL_FILE,
    SKILLS,
    TOOLS,
    OwnFolder,
    ReadSkill,
    instructions_too_long,
    is_tool_name,
    refused_line,
    shared_problem,
)
from lamplighter.app.policy_settings import check_rules, read_policy
from lamplighter.app.run_offers import offers_of
from lamplighter.app.skill_header import read_skill_file
from lamplighter.app.thinking_levels import entry_levels
from lamplighter.core import (
    ARTIFACT_KINDS,
    DEFAULT_SCREEN,
    DEFAULT_SUB_RUNS,
    ContextSettings,
    MemorySettings,
    PolicySettings,
    Route,
    RunSettings,
    ScreenSettings,
    SubRunSettings,
    artifact_entries,
    check_screen,
    run_tools,
    with_artifacts,
)
from lamplighter.ports import (
    EffortRange,
    Failure,
    JsonObject,
    JsonValue,
    canonical_json,
    config_record_id,
    from_plain,
    read_saved_json,
)

SOURCE = "config_record"
VERSION = 1
RECORD_KEYS = frozenset(
    {"v", "settings", "instructions", "skills", "tool_descriptions"}
)
BEHAVIOUR_TABLES = frozenset(
    {"models", "routes", "run", "tools", "context", "policy", "memory"}
)
BROWSER = "browser"
# The tables a record holds only when they are not the default.
SUB_RUNS_TABLE = "sub_runs"
SCREEN_TABLE = "screen"
_OPTIONAL_TABLES = frozenset({SUB_RUNS_TABLE, SCREEN_TABLE})
# Where a run happens, not how it behaves: each trial of the bench has its
# own folders, and two machines have their own command PATH and own folder.
TOOL_PLACE = ("work_dir", "scratch_dir", "shell_path")
CONTEXT_PLACE = ("own_dir",)
SCREEN_PLACE = ("server_dir",)
# A hosted model's name that moves to a newer model when one comes out.
MOVING_ALIAS = "-latest"
_REFERENCE_ENDINGS = (".md", ".txt")


class _Refused(Exception):
    """A record that breaks a rule, with the reason in words."""


def config_record(config: Config) -> JsonObject:
    """Give the record of the settings that were read: their behaviour and your texts.

    The texts are those `config.own` kept: a skill or a tool description
    left out at reading is not in the record, so the record is what runs.
    """
    own = config.own
    behaviour = _Behaviour(
        config.models,
        config.routes,
        config.run,
        config.tools,
        config.context,
        config.policy,
        config.memory,
        config.browser,
        config.sub_runs,
        config.screen,
    )
    return {
        "v": VERSION,
        "settings": _written(behaviour),
        "instructions": own.instructions,
        "skills": {skill.name: _skill_files(skill) for skill in own.skills},
        "tool_descriptions": dict(own.tool_descriptions),
    }


@dataclass(frozen=True, slots=True)
class Draft:
    """Your draft's record, and each line of what reading your own folder left out.

    `labels` gives the plain name the settings file gives each model that
    has one, by the model's name, and `yours` what runs each model you put
    on this Mac yourself, with where that is. `shown_as` gives the name you
    gave a model in the app. `levels` says how hard each model can be told to
    think, which for one on this Mac may take where its files are to know. The
    record leaves all four out.
    """

    record: JsonObject
    left_out: tuple[str, ...]
    labels: Mapping[str, str] = dataclasses.field(default_factory=dict[str, str])
    yours: Mapping[str, YourServer] = dataclasses.field(
        default_factory=dict[str, YourServer]
    )
    shown_as: Mapping[str, str] = dataclasses.field(default_factory=dict[str, str])
    levels: Mapping[str, EffortRange] = dataclasses.field(
        default_factory=dict[str, EffortRange]
    )


def read_draft(settings: Path) -> Draft | str:
    """Read your draft: the settings file and your own folder.

    It gives why they do not load, in words, when they do not. A skill or
    tool description that the reading left out is not in the record, and
    `left_out` says why each was.
    """
    try:
        config = load_config(settings)
    except ValueError as error:
        return str(error)
    labels = {e.name: e.label for e in config.models if e.label is not None}
    yours = {e.name: e.yours for e in config.models if e.yours is not None}
    shown_as = {e.name: e.shown_as for e in config.models if e.shown_as is not None}
    levels = {e.name: entry_levels(e) for e in config.models}
    left_out = tuple(config.own.refused)
    return Draft(config_record(config), left_out, labels, yours, shown_as, levels)


# Gives your draft as `read_draft` reads it from the settings file given,
# or why it does not load. The marks of one pass share one that reads
# each file once: see `marks_of`.
type DraftReader = Callable[[Path], Awaitable[Draft | str]]


async def draft_now(settings: Path) -> Draft | str:
    """Read your draft from its files now, or give why it does not load.

    Reading parses the settings file and checks your own folder, which
    takes milliseconds, so it runs beside the event loop and the loop
    goes on serving. A settings file moved or taken away while the
    service runs is a draft that does not load, as one that does not
    parse is.
    """
    return await asyncio.to_thread(_draft_or_why, settings)


def _draft_or_why(settings: Path) -> Draft | str:
    try:
        return read_draft(settings)
    except OSError as error:
        return f"The settings file does not read: {error.strerror}."


def refused_config(record: JsonObject) -> Failure | None:
    """Give why a record may not be stored, as `invalid_input`, or None.

    The first rule broken answers, in this order: the record's shape, with
    `v` 1 and no float; a behaviour table its own readers refuse, which
    takes in a route table with no route for every run, a policy rule
    that takes an id kept for the policy's fixed cases, and a browser
    result cap over the tools' cap; a hosted model
    named by an alias that moves; a skill whose name, header or files
    break the skill rules; a tool description too long, or of no tool's
    name; a text with a control character other than a tab or a newline,
    or a format character; and a front that does not fit a model's limit,
    or a skill too long to load, by the checks the draft passed when it
    was read. Whether a described tool exists is not checked here, so a
    stored record never turns into one that is refused when the code
    loses a tool.
    """
    refused = why_refused(record)
    if refused is None:
        return None
    return Failure(
        kind="invalid_input",
        effect="none",
        message=f"The config is refused: {refused}.",
        source=SOURCE,
    )


def why_refused(record: JsonObject) -> str | None:
    """Give why `refused_config` refuses the record, or None when it does not."""
    try:
        _check_shape(record)
        settings = cast(JsonObject, record["settings"])
        behaviour = _behaviour(settings)
        _check_written_form(settings, behaviour)
        _check_hosted_names(behaviour.models)
        folder = own_folder_of(record)
        _check_tool_descriptions(record)
        _check_texts(record)
        _check_instructions_size(folder, behaviour.context)
        _check_rules(behaviour, _checked_front(folder, behaviour))
    except _Refused as refused:
        return str(refused)
    return None


def config_from_record(record: JsonObject, place: Place) -> Config:
    """Give the config of a stored record, to run where `place` says.

    Raises ValueError when `refused_config` refuses the record, when it
    runs a local model whose server the place does not name, or when the
    record's tool settings and the place do not fit together by the checks
    across sections that `load_config` runs, or when it has a browser and
    the place names no browser programs. A description of a tool this
    code no longer has is left out and named in `own.refused`, as when
    your own folder is read. For any other record `config_record` gives
    the record back, so a run of it is a run of what was stored. The
    config keeps the record's id either way, as `stored_as`.
    """
    refused = refused_config(record)
    if refused is not None:
        raise ValueError(refused.message)
    behaviour = _behaviour(cast(JsonObject, record["settings"]))
    models = tuple(
        with_server_place(entry, place.servers) for entry in behaviour.models
    )
    tools = dataclasses.replace(
        behaviour.tools,
        work_dir=place.work_dir,
        scratch_dir=place.scratch_dir,
        shell_path=place.shell_path,
    )
    context = dataclasses.replace(behaviour.context, own_dir=place.own_dir)
    screen = dataclasses.replace(behaviour.screen, server_dir=place.screen_server_dir)
    browser = _browser_with_place(behaviour.browser, place)
    check_across(
        place.store,
        tools,
        context,
        place.checks,
        (place.settings_dir, place.checkout, place.bench_dir),
    )
    # The models of the ladders, as `load_config` counts the front with.
    on_ladders = {name for route in behaviour.routes for name in route.models}
    profiles = {
        entry.name: entry.profile
        for entry in behaviour.models
        if entry.name in on_ladders
    }
    own = checked_own(
        own_folder_of(record),
        profiles,
        behaviour.run,
        tools,
        context,
        behaviour.memory,
        offers_of(behaviour.sub_runs, behaviour.browser, behaviour.models),
    )
    return Config(
        models=models,
        routes=behaviour.routes,
        store=place.store,
        run=behaviour.run,
        tools=tools,
        traces=place.traces,
        context=context,
        own=own,
        policy=behaviour.policy,
        memory=behaviour.memory,
        settings_dir=place.settings_dir,
        checkout=place.checkout,
        checks=place.checks,
        service=place.service,
        stored_as=config_record_id(record),
        browser=browser,
        sub_runs=behaviour.sub_runs,
        code=place.code,
        bench_dir=place.bench_dir,
        screen=screen,
    )


def _browser_with_place(
    browser: BrowserSettings | None, place: Place
) -> BrowserSettings | None:
    if browser is None:
        return None
    if place.browser is None:
        raise ValueError(
            "the config runs a browser, and the settings file has no [browser]"
            " section to say where its programs are"
        )
    return with_place(browser, place.browser)


def record_of(data: bytes) -> JsonObject:
    """Read a stored config's file back into its record.

    Raises ValueError when the bytes are not UTF-8 JSON text of an object.
    Whether the record may be run is `config_from_record`'s to say.
    """
    record = read_saved_json(data.decode("utf-8"))
    if not isinstance(record, dict):
        raise ValueError("a stored config is a JSON object")
    return record


def own_folder_of(record: JsonObject) -> OwnFolder:
    """Give the texts of a record as your own folder would hold them.

    The record is one `refused_config` let through. Each file's hash is
    that of its text in UTF-8, as it is of the file that was read.
    """
    instructions = record["instructions"]
    skills = cast(Mapping[str, JsonObject], record["skills"])
    descriptions = sorted(cast(Mapping[str, str], record["tool_descriptions"]).items())
    instructions_file = (
        None
        if instructions is None
        else (INSTRUCTIONS, _sha256(cast(str, instructions)))
    )
    return OwnFolder(
        instructions=cast(str | None, instructions),
        instructions_file=instructions_file,
        skills=tuple(_skill(name, files) for name, files in sorted(skills.items())),
        refused=(),
        tool_descriptions=tuple(descriptions),
        tool_files=tuple(
            (f"{TOOLS}/{name}.md", _sha256(text)) for name, text in descriptions
        ),
    )


def _model_table(entry: ModelEntry) -> JsonObject:
    profile = entry.profile
    table: dict[str, JsonValue] = {
        "name": entry.name,
        "adapter": profile.adapter,
        "model": profile.model,
        "window": profile.window,
        "max_output": profile.max_output,
        "tool_calls": profile.tool_calls,
        "cache_hints": profile.cache_hints,
        "count_error_permille": profile.count_error_permille,
        "concurrent_requests": profile.concurrent_requests,
    }
    if not profile.stays_on_mac and profile.adapter not in PROVIDERS:
        table[API] = CHAT_COMPLETIONS
    # Left out when the file could leave it out, so the config id of a model
    # written before images stays as it was.
    if profile.images != sees_unless_said(profile.adapter):
        table["images"] = profile.images
    # Left out when the entry has none, for the same reason.
    table.update(thinking_fields(EffortRange(profile.efforts, profile.usual_effort)))
    if entry.prices is not None:
        prices = cast(dict[str, JsonValue], _plain(entry.prices))
        # Left out when unset, as the file leaves it out, so the config id of
        # a model with no price for the hour stays as before.
        if prices["cache_write_hour"] is None:
            del prices["cache_write_hour"]
        table["prices"] = prices
    if entry.yours is not None and profile.adapter == "openai_chat":
        # Ollama's adapter names its server already.
        table[APP] = entry.yours.kind
    if entry.local is not None:
        local = entry.local
        table["weights_sha256"] = local.weights_sha256
        table["server"] = local.server
        table["count"] = local.count
        table["call_markers"] = list(local.call_markers)
        # Left out when unset, as the file leaves it out, so the record of a
        # model with no cap, and the config id made from it, stay as before.
        if local.thinking_cap is not None:
            table["thinking_cap"] = local.thinking_cap
    return table


def _run_table(run: RunSettings) -> JsonObject:
    # A trial's limit that is not set is left out, as the file leaves it out.
    return {key: value for key, value in _plain(run).items() if value is not None}


def _policy_table(policy: PolicySettings) -> JsonObject:
    # A field a rule leaves unset is left out, as the file leaves it out.
    rules: list[JsonValue] = []
    for rule in policy.rules:
        table: dict[str, JsonValue] = {"id": rule.id, "decision": rule.decision}
        if rule.tool is not None:
            table["tool"] = rule.tool
        if rule.action_class is not None:
            table["action_class"] = rule.action_class
        if rule.command is not None:
            table["command"] = list(rule.command)
        rules.append(table)
    return {"approval_minutes": policy.approval_minutes, "rules": rules}


def _skill_files(skill: ReadSkill) -> JsonObject:
    files: dict[str, JsonValue] = {SKILL_FILE: skill.text}
    for name, text in skill.references:
        files[f"{REFERENCES}/{name}"] = text
    if skill.shared is not None:
        files[SHARED_FILE] = skill.shared
    return {"files": files}


def _plain(record: object) -> JsonObject:
    return cast(JsonObject, dataclasses.asdict(cast(Any, record)))


def _without(table: JsonObject, keys: tuple[str, ...]) -> JsonObject:
    return {key: value for key, value in table.items() if key not in keys}


def _check_shape(record: JsonObject) -> None:
    if frozenset(record) != RECORD_KEYS:
        raise _Refused(
            f"it must have exactly the keys {', '.join(sorted(RECORD_KEYS))}"
        )
    if type(record["v"]) is not int or record["v"] != VERSION:
        raise _Refused(f"v must be {VERSION}")
    settings = record["settings"]
    optional = _OPTIONAL_TABLES | {BROWSER}
    if (
        not isinstance(settings, dict)
        or frozenset(settings) - optional != BEHAVIOUR_TABLES
    ):
        raise _Refused(
            f"settings must hold exactly {', '.join(sorted(BEHAVIOUR_TABLES))},"
            f" may hold {BROWSER}, and holds {' and '.join(sorted(_OPTIONAL_TABLES))}"
            " each when it is not the default"
        )
    if not isinstance(record["instructions"], str | None):
        raise _Refused("instructions must be a text or null")
    skills = record["skills"]
    if not isinstance(skills, dict) or not all(
        isinstance(files, dict)
        and set(files) == {"files"}
        and isinstance(files["files"], dict)
        and all(isinstance(text, str) for text in files["files"].values())
        for files in skills.values()
    ):
        raise _Refused('skills must map each name to {"files": {path: text}}')
    descriptions = record["tool_descriptions"]
    if not isinstance(descriptions, dict) or not all(
        isinstance(text, str) for text in descriptions.values()
    ):
        raise _Refused("tool_descriptions must map each tool's name to a text")
    try:
        # A lone surrogate passes the canonical form but has no UTF-8.
        canonical_json(record).encode("utf-8")
    except ValueError as error:
        raise _Refused(f"it has no canonical form: {error}") from error


@dataclass(frozen=True, slots=True)
class _Behaviour:
    # The behaviour tables as their readers give them.
    models: tuple[ModelEntry, ...]
    routes: tuple[Route, ...]
    run: RunSettings
    tools: ToolSettings
    context: ContextSettings
    policy: PolicySettings
    memory: MemorySettings
    browser: BrowserSettings | None
    sub_runs: SubRunSettings
    screen: ScreenSettings


def _behaviour(settings: JsonObject) -> _Behaviour:
    # Each table read as the settings file's is, with the place fields of
    # the tools and the context left empty: they are not in a record.
    try:
        models = read_model_behaviour(settings["models"])
        routes = read_routes(settings["routes"])
        policy = read_policy(settings["policy"])
        run = from_plain(RunSettings, with_unset(RunSettings, settings["run"]))
        check_run(run)
        tools = _with_place(ToolSettings, settings["tools"], TOOL_PLACE)
        check_tool_ranges(tools)
        context = _with_place(ContextSettings, settings["context"], CONTEXT_PLACE)
        check_context_ranges(context)
        memory = from_plain(MemorySettings, settings["memory"])
        check_memory(memory)
        sub_runs = _sub_runs(settings)
        screen = _screen(settings)
        check_table(models, routes, run.model_max_output)
        browser = _browser_of(settings, tools)
    except ValueError as error:
        raise _Refused(str(error)) from error
    return _Behaviour(
        models, routes, run, tools, context, policy, memory, browser, sub_runs, screen
    )


def _browser_of(settings: JsonObject, tools: ToolSettings) -> BrowserSettings | None:
    if BROWSER not in settings:
        return None
    browser = read_browser_behaviour(settings[BROWSER])
    check_browser_cap(browser, tools.output_cap_chars)
    return browser


def _sub_runs(settings: JsonObject) -> SubRunSettings:
    # A record without the table runs with the default, as the code that
    # stored it did before sub-runs existed.
    if SUB_RUNS_TABLE not in settings:
        return DEFAULT_SUB_RUNS
    return from_plain(SubRunSettings, settings[SUB_RUNS_TABLE])


def _screen(settings: JsonObject) -> ScreenSettings:
    # A record without the table runs with the screen off, as the code that
    # stored it did before the screen existed. Its folder is the place's.
    if SCREEN_TABLE not in settings:
        return DEFAULT_SCREEN
    screen = _with_place(ScreenSettings, settings[SCREEN_TABLE], SCREEN_PLACE)
    screen = dataclasses.replace(screen, server_dir=DEFAULT_SCREEN.server_dir)
    check_screen(screen)
    return screen


def _screen_behaviour(screen: ScreenSettings) -> ScreenSettings:
    # The screen as a record compares it: without where its program is.
    return dataclasses.replace(screen, server_dir=DEFAULT_SCREEN.server_dir)


def _written(behaviour: _Behaviour) -> JsonObject:
    # The tables in the one form a record holds them, so that two records
    # of the same behaviour are the same bytes.
    written: dict[str, JsonValue] = {
        "models": [_model_table(entry) for entry in behaviour.models],
        "routes": [
            {"id": route.id, "when": route.when, "models": list(route.models)}
            for route in behaviour.routes
        ],
        "run": _run_table(behaviour.run),
        "tools": _without(_plain(behaviour.tools), TOOL_PLACE),
        "context": _without(_plain(behaviour.context), CONTEXT_PLACE),
        "policy": _policy_table(behaviour.policy),
        "memory": _plain(behaviour.memory),
    }
    if behaviour.browser is not None:
        written[BROWSER] = browser_table(behaviour.browser)
    if behaviour.sub_runs != DEFAULT_SUB_RUNS:
        written[SUB_RUNS_TABLE] = _plain(behaviour.sub_runs)
    if _screen_behaviour(behaviour.screen) != DEFAULT_SCREEN:
        written[SCREEN_TABLE] = _without(_plain(behaviour.screen), SCREEN_PLACE)
    return written


def _check_written_form(settings: JsonObject, behaviour: _Behaviour) -> None:
    # A table its reader takes but in another form, such as a rule with a
    # field set to null where the record leaves it out, would give the
    # same behaviour a second id.
    written = _written(behaviour)
    for table in sorted(_OPTIONAL_TABLES):
        if table in settings and table not in written:
            raise _Refused(
                f"settings.{table} holds the default, which a record leaves out"
            )
    # The browser's table is in `written` when, and only when, it is here,
    # and each other table too, once a default is refused above.
    for table in sorted(settings):
        if canonical_json(settings[table]) != canonical_json(written[table]):
            raise _Refused(
                f"settings.{table} is not in the form a record holds it, the form"
                " config_record writes"
            )


def _with_place[T](record_type: type[T], table: JsonValue, place: tuple[str, ...]) -> T:
    if not isinstance(table, dict):
        raise ValueError(f"{record_type.__name__} must be a table")
    taken = sorted(set(place) & set(table))
    if taken:
        raise ValueError(f"{taken[0]} says where a run happens, not how it behaves")
    return from_plain(record_type, {**table, **dict.fromkeys(place, "")})


def _check_hosted_names(models: tuple[ModelEntry, ...]) -> None:
    for entry in models:
        hosted = not entry.profile.stays_on_mac
        if hosted and entry.profile.model.endswith(MOVING_ALIAS):
            raise _Refused(
                f"model {entry.name} is named {entry.profile.model}, an alias that"
                " moves to a newer model: name the model's own id"
            )


def _skill(name: str, entry: JsonObject) -> ReadSkill:
    files = cast(Mapping[str, str], entry["files"])
    text = files.get(SKILL_FILE)
    if text is None:
        raise _Refused(f"skill {name} has no {SKILL_FILE}")
    read = read_skill_file(text)
    if isinstance(read, str):
        raise _Refused(f"skill {name}: {read}")
    if read.name != name:
        raise _Refused(f"skill {name} has the name {read.name} in its header")
    references = [
        _reference(name, path)
        for path in sorted(files)
        if path not in (SKILL_FILE, SHARED_FILE)
    ]
    if len(references) > MOST_REFERENCES:
        raise _Refused(f"skill {name} has more than {MOST_REFERENCES} references")
    shared = files.get(SHARED_FILE)
    if shared is not None:
        if not read.kept_here:
            raise _Refused(f"skill {name} has {SHARED_FILE} and is not kept here")
        problem = shared_problem(name, shared)
        if problem is not None:
            raise _Refused(f"skill {name}: {problem}")
    base = f"{SKILLS}/{name}"
    return ReadSkill(
        name=read.name,
        description=read.description,
        body=read.body,
        references=tuple((file, files[f"{REFERENCES}/{file}"]) for file in references),
        files=tuple(
            (f"{base}/{path}", _sha256(files[path]))
            for path in sorted(files, key=lambda path: (path != SKILL_FILE, path))
        ),
        text=text,
        outside=read.outside,
        by_others=read.came_from is not None,
        on=read.on,
        kept_here=read.kept_here,
        shared=shared,
    )


def _reference(skill: str, path: str) -> str:
    # The name of a reference file, from its path in the skill's folder.
    folder, _, file = path.partition("/")
    plain = file and all(c.isascii() and (c.isalnum() or c in "._-") for c in file)
    # A plain name ends .md or .txt, so it is never "." or "..".
    if folder != REFERENCES or not plain or not file.endswith(_REFERENCE_ENDINGS):
        raise _Refused(
            f"skill {skill} has the file {path!r}: a skill holds {SKILL_FILE} and"
            f" files in {REFERENCES}/ with a plain name ending .md or .txt"
        )
    return file


def _check_tool_descriptions(record: JsonObject) -> None:
    descriptions = cast(Mapping[str, str], record["tool_descriptions"])
    for name, text in descriptions.items():
        if not is_tool_name(name):
            raise _Refused(f"{name!r} is not a tool's name")
        if len(text) > MOST_TOOL_DESCRIPTION_CHARS:
            raise _Refused(
                f"the description of {name} is {len(text)} characters, over the"
                f" most of {MOST_TOOL_DESCRIPTION_CHARS}"
            )


def _check_texts(record: JsonObject) -> None:
    hidden = hidden_in(record, "the record")
    if hidden is not None:
        raise _Refused(hidden)


def _check_instructions_size(folder: OwnFolder, context: ContextSettings) -> None:
    if folder.instructions is None:
        return
    too_long = instructions_too_long(
        len(folder.instructions.encode("utf-8")),
        context.max_instructions_tokens,
        context.estimate_bytes_per_token,
    )
    if too_long is not None:
        raise _Refused(f"{INSTRUCTIONS} {too_long}")


def _checked_front(folder: OwnFolder, behaviour: _Behaviour) -> OwnContext:
    profiles = {entry.name: entry.profile for entry in behaviour.models}
    try:
        own = checked_own(
            folder,
            profiles,
            behaviour.run,
            behaviour.tools,
            behaviour.context,
            behaviour.memory,
            offers_of(behaviour.sub_runs, behaviour.browser, behaviour.models),
        )
    except ValueError as error:
        raise _Refused(str(error)) from error
    # A description of a tool the code does not have is left out at a run
    # and not refused here, so only a skill left out refuses the record.
    kept = {skill.name for skill in own.skills}
    left_out = [skill.name for skill in folder.skills if skill.name not in kept]
    if left_out:
        # The line `checked_own` wrote for it, up to the reason.
        start = refused_line(left_out[0], "")
        line = next(line for line in own.refused if line.startswith(start[:-1]))
        raise _Refused(line.removesuffix("."))
    return own


def _check_rules(behaviour: _Behaviour, own: OwnContext) -> None:
    # The policy's rules against the tools a run of this record lists, as
    # a run's start checks them.
    offers = offers_of(behaviour.sub_runs, behaviour.browser, behaviour.models)
    entries = run_tools(
        builtin_entries(behaviour.tools, own.loadable(), offers.sees_images),
        behaviour.memory,
        offers.kinds,
        behaviour.tools.output_cap_chars,
        offers.site_names,
    )
    entries = with_artifacts(entries, artifact_entries(ARTIFACT_KINDS))
    try:
        check_rules(
            behaviour.policy.rules, {entry.spec.name: entry for entry in entries}
        )
    except ValueError as error:
        raise _Refused(str(error)) from error


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
