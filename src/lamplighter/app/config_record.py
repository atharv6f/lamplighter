"""A config as one stored record: what decides how a run behaves, and its checks.

The record is plain JSON with five keys. `settings` holds each behaviour
table of the settings file in the form the file writes it, read and
checked by the same readers as the file, less the fields that say where a
run happens. The other three hold the texts of your own folder. The id of
a record is the SHA-256 of its canonical JSON, so the same behaviour gives
the same id on any machine.
"""

import dataclasses
import hashlib
import unicodedata
from collections.abc import Mapping
from typing import Any, cast

from lamplighter.adapters.builtin_tools import ToolSettings
from lamplighter.app.config import (
    Config,
    check_context_ranges,
    check_memory,
    check_run,
    check_tool_ranges,
)
from lamplighter.app.model_settings import (
    ModelEntry,
    check_table,
    read_model_behaviour,
    read_routes,
)
from lamplighter.app.own_context import checked_own
from lamplighter.app.own_files import (
    INSTRUCTIONS,
    MOST_REFERENCES,
    MOST_TOOL_DESCRIPTION_CHARS,
    REFERENCES,
    SKILL_FILE,
    SKILLS,
    TOOLS,
    OwnFolder,
    ReadSkill,
)
from lamplighter.app.policy_settings import read_policy
from lamplighter.app.skill_header import read_skill_file
from lamplighter.core import (
    ContextSettings,
    MemorySettings,
    PolicySettings,
    RunSettings,
)
from lamplighter.ports import Failure, JsonObject, JsonValue, canonical_json, from_plain

SOURCE = "config_record"
VERSION = 1
RECORD_KEYS = frozenset(
    {"v", "settings", "instructions", "skills", "tool_descriptions"}
)
BEHAVIOUR_TABLES = frozenset(
    {"models", "routes", "run", "tools", "context", "policy", "memory"}
)
# Where a run happens, not how it behaves: each trial of the bench has its
# own folders, and two machines have their own command PATH and own folder.
TOOL_PLACE = ("work_dir", "scratch_dir", "shell_path")
CONTEXT_PLACE = ("own_dir",)
# A hosted model's name that moves to a newer model when one comes out.
_MOVING_ALIAS = "-latest"
_REFERENCE_ENDINGS = (".md", ".txt")
# Characters a text may hold that Unicode counts as control characters.
_ALLOWED_CONTROLS = frozenset({"\t", "\n"})


class _Refused(Exception):
    """A record that breaks a rule, with the reason in words."""


def config_record(config: Config) -> JsonObject:
    """Give the record of the settings that were read: their behaviour and your texts.

    The texts are those `config.own` kept: a skill or a tool description
    left out at reading is not in the record, so the record is what runs.
    """
    own = config.own
    return {
        "v": VERSION,
        "settings": {
            "models": [_model_table(entry) for entry in config.models],
            "routes": [
                {"id": route.id, "when": route.when, "models": list(route.models)}
                for route in config.routes
            ],
            "run": _plain(config.run),
            "tools": _without(_plain(config.tools), TOOL_PLACE),
            "context": _without(_plain(config.context), CONTEXT_PLACE),
            "policy": _policy_table(config.policy),
            "memory": _plain(config.memory),
        },
        "instructions": own.instructions,
        "skills": {skill.name: _skill_files(skill) for skill in own.skills},
        "tool_descriptions": dict(own.tool_descriptions),
    }


def refused_config(record: JsonObject) -> Failure | None:
    """Give why a record may not be stored, as `invalid_input`, or None.

    The first rule broken answers, in this order: the record's shape, with
    `v` 1 and no float; a behaviour table its own readers refuse, which
    takes in a route table with no route for every run, and a policy rule
    that takes an id kept for the policy's fixed cases; a hosted model
    named by an alias that moves; a skill whose name, header or files
    break the skill rules; a tool description too long, or of no tool's
    name; a text with a control character other than a tab or a newline,
    or a format character; and a front that does not fit a model's limit,
    or a skill too long to load, by the checks the draft passed when it
    was read. Whether a described tool exists is not checked here, so a
    stored record never turns into one that is refused when the code
    loses a tool.
    """
    try:
        _check_shape(record)
        behaviour = _behaviour(cast(JsonObject, record["settings"]))
        _check_hosted_names(behaviour[0])
        folder = own_folder_of(record)
        _check_tool_descriptions(record)
        _check_texts(record)
        _check_front(folder, behaviour)
    except _Refused as refused:
        return Failure(
            kind="invalid_input",
            effect="none",
            message=f"The config is refused: {refused}.",
            source=SOURCE,
        )
    return None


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
    if entry.prices is not None:
        table["prices"] = _plain(entry.prices)
    if entry.local is not None:
        local = entry.local
        table["weights_sha256"] = local.weights_sha256
        table["server"] = local.server
        table["count"] = local.count
        table["call_markers"] = list(local.call_markers)
    return table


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
    if not isinstance(settings, dict) or frozenset(settings) != BEHAVIOUR_TABLES:
        raise _Refused(
            f"settings must hold exactly {', '.join(sorted(BEHAVIOUR_TABLES))}"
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
        canonical_json(record)
    except ValueError as error:
        raise _Refused(f"it has no canonical form: {error}") from error


def _behaviour(
    settings: JsonObject,
) -> tuple[
    tuple[ModelEntry, ...],
    RunSettings,
    ToolSettings,
    ContextSettings,
    MemorySettings,
]:
    # Each table read as the settings file's is, with the place fields of
    # the tools and the context left empty: they are not in a record.
    try:
        models = read_model_behaviour(settings["models"])
        routes = read_routes(settings["routes"])
        read_policy(settings["policy"])
        run = from_plain(RunSettings, settings["run"])
        check_run(run)
        tools = _with_place(ToolSettings, settings["tools"], TOOL_PLACE)
        check_tool_ranges(tools)
        context = _with_place(ContextSettings, settings["context"], CONTEXT_PLACE)
        check_context_ranges(context)
        memory = from_plain(MemorySettings, settings["memory"])
        check_memory(memory)
        check_table(models, routes, run.model_max_output)
    except ValueError as error:
        raise _Refused(str(error)) from error
    return models, run, tools, context, memory


def _with_place[T](record_type: type[T], table: JsonValue, place: tuple[str, ...]) -> T:
    if not isinstance(table, dict):
        raise ValueError(f"{record_type.__name__} must be a table")
    taken = sorted(set(place) & set(table))
    if taken:
        raise ValueError(f"{taken[0]} says where a run happens, not how it behaves")
    return from_plain(record_type, {**table, **dict.fromkeys(place, "")})


def _check_hosted_names(models: tuple[ModelEntry, ...]) -> None:
    for entry in models:
        if entry.local is None and entry.profile.model.endswith(_MOVING_ALIAS):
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
        _reference(name, path) for path in sorted(files) if path != SKILL_FILE
    ]
    if len(references) > MOST_REFERENCES:
        raise _Refused(f"skill {name} has more than {MOST_REFERENCES} references")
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
        if (
            not name
            or not name[0].isalpha()
            or not all(
                c.isascii() and (c.islower() or c.isdigit() or c == "_") for c in name
            )
        ):
            raise _Refused(f"{name!r} is not a tool's name")
        if len(text) > MOST_TOOL_DESCRIPTION_CHARS:
            raise _Refused(
                f"the description of {name} is {len(text)} characters, over the"
                f" most of {MOST_TOOL_DESCRIPTION_CHARS}"
            )


def _check_texts(value: JsonValue, where: str = "the record") -> None:
    if isinstance(value, str):
        odd = next((c for c in value if _is_hidden(c)), None)
        if odd is not None:
            raise _Refused(
                f"{where} holds the character U+{ord(odd):04X}: a text may hold no"
                " control character but a tab or a newline, and no format character"
            )
    elif isinstance(value, dict):
        for key, item in value.items():
            _check_texts(item, key)
    elif isinstance(value, list):
        for item in value:
            _check_texts(item, where)


def _is_hidden(character: str) -> bool:
    category = unicodedata.category(character)
    if category == "Cc":
        return character not in _ALLOWED_CONTROLS
    return category == "Cf"


def _check_front(
    folder: OwnFolder,
    behaviour: tuple[
        tuple[ModelEntry, ...],
        RunSettings,
        ToolSettings,
        ContextSettings,
        MemorySettings,
    ],
) -> None:
    models, run, tools, context, memory = behaviour
    profiles = {entry.name: entry.profile for entry in models}
    try:
        own = checked_own(folder, profiles, run, tools, context, memory)
    except ValueError as error:
        raise _Refused(str(error)) from error
    # A description of a tool the code does not have is left out at a run
    # and not refused here, so only a skill left out refuses the record.
    kept = {skill.name for skill in own.skills}
    left_out = [skill.name for skill in folder.skills if skill.name not in kept]
    if left_out:
        line = next(line for line in own.refused if f"/{left_out[0]} " in line)
        raise _Refused(line.removesuffix("."))


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
