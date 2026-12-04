"""Two hashes over the settings that shape a run: one for this machine, one for any."""

import dataclasses
import hashlib
from collections.abc import Sequence

from lamplighter.core.context_settings import ContextSettings
from lamplighter.core.memory_settings import MemorySettings
from lamplighter.core.policy import PolicySettings
from lamplighter.core.route_table import Route
from lamplighter.core.run_spec import RunSettings
from lamplighter.ports import CheckRef, JsonObject, ToolEntry, saved_json

type OwnFiles = Sequence[tuple[str, str]]


def config_id(
    models: Sequence[object],
    routes: Sequence[Route],
    run: RunSettings,
    tools: Sequence[ToolEntry],
    tool_settings: JsonObject,
    wall: JsonObject,
    private: bool,
    context: ContextSettings,
    own_files: OwnFiles,
    policy: PolicySettings,
    memory: MemorySettings,
    check: CheckRef,
    max_repairs: int,
) -> str:
    """Give the SHA-256 of the saved JSON of the thirteen, as 64 hex characters.

    `models` are the settings' model entries, each a record with all its
    fields and its prices, and `routes` the rule table, both in the order of
    the file. So a new weights hash, server version, window, ladder or
    route id each give a new id. `tools` are the entries, each with its
    spec, class, cap and three flags. `tool_settings` is the settings file's
    section for the tools, and `wall` the executor's record of its wall, so
    a new version of the system or a moved work folder each give a new id.
    `private` is the run's own flag, so a private run never carries on a run
    that was not private, nor the other way. `context` is the context
    settings, and `own_files` a pair of a path and a SHA-256 for each file
    of your own folder that was read and kept, sorted by path. So an edit
    to AGENTS.md or a skill, or a file moved from one skill to another,
    gives a new id. `policy` is the settings file's policy, every rule with
    every field in the order of the file, so a changed rule gives a new id.
    `memory` is the whole `[memory]` table. What memory holds is not in
    it, since it changes many times a day: each session records the index
    it got instead.
    `check` is the check that judges the run, with its hash, so a job's
    run is never carried on under another check, nor another version of it.
    `max_repairs` is how many repairs a failed check may start, so a run
    never carries on one that would hold its reply under another rule.

    A run saves it when it starts, so a run found open under other settings
    after a restart is ended and not carried on. The saved form is hashed,
    and not the canonical one, because a tool's schema may hold a number
    with a decimal point, which the canonical form refuses.
    """
    text = saved_json(
        {
            "models": models,
            "routes": routes,
            "run": run,
            "tools": tools,
            "tool_settings": tool_settings,
            "wall": wall,
            "private": private,
            "context": context,
            "own_files": own_files,
            "policy": policy,
            "memory": memory,
            "check": check,
            "max_repairs": max_repairs,
        }
    )
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# Where a config runs and not what it is: each trial of the bench has its
# own folders, and two machines have their own command PATH.
_PLACE_SETTINGS = ("work_dir", "scratch_dir", "shell_path")


def portable_config_id(
    models: Sequence[object],
    routes: Sequence[Route],
    run: RunSettings,
    tools: Sequence[ToolEntry],
    tool_settings: JsonObject,
    context: ContextSettings,
    own_files: OwnFiles,
    policy: PolicySettings,
    memory: MemorySettings,
) -> str:
    """Give one hash that names the same settings on any machine, as 64 hex characters.

    It is `config_id` without the wall, the private flag, the two tool
    folders, the command PATH and the path of your own folder. So one
    settings file gives one id on this Mac and in every trial of the bench,
    where each trial has a work folder of its own. What your own folder
    holds is kept: it changes what the model reads.
    """
    kept = {
        key: value for key, value in tool_settings.items() if key not in _PLACE_SETTINGS
    }
    text = saved_json(
        {
            "models": models,
            "routes": routes,
            "run": run,
            "tools": tools,
            "tool_settings": kept,
            "context": {
                key: value
                for key, value in dataclasses.asdict(context).items()
                if key != "own_dir"
            },
            "own_files": own_files,
            "policy": policy,
            "memory": memory,
        }
    )
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
