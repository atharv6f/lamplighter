"""The hash over the settings that shape a run on this machine."""

import hashlib
from collections.abc import Sequence

from lamplighter.core.connector_grant import GrantedSet
from lamplighter.core.context_settings import ContextSettings
from lamplighter.core.memory_settings import MemorySettings
from lamplighter.core.policy import PolicySettings
from lamplighter.core.route_table import Route
from lamplighter.core.run_spec import RunSettings
from lamplighter.core.screen_settings import DEFAULT_SCREEN, ScreenSettings
from lamplighter.core.sub_run_settings import SubRunSettings
from lamplighter.ports import (
    CheckRef,
    JsonObject,
    JsonValue,
    ToolEntry,
    json_in_order,
    saved_json,
    to_plain,
)

type OwnFiles = Sequence[tuple[str, str]]


def config_id(
    models: Sequence[object],
    routes: Sequence[Route],
    run: RunSettings,
    tools: Sequence[ToolEntry],
    tool_settings: JsonObject,
    wall: JsonObject,
    kept_here: bool,
    context: ContextSettings,
    own_files: OwnFiles,
    policy: PolicySettings,
    memory: MemorySettings,
    sub_runs: SubRunSettings,
    offered: Sequence[str],
    browser: JsonObject | None,
    connector_sets: Sequence[GrantedSet],
    preloaded_sets: Sequence[str],
    check: CheckRef,
    max_repairs: int,
    fixed_texts: Sequence[str],
    screen: ScreenSettings = DEFAULT_SCREEN,
) -> str:
    """Give the SHA-256 of the saved JSON of the parts, as 64 hex characters.

    `models` are the settings' model entries, each a record with its prices
    and every field that changes a run, and `routes` the rule table, both in
    the order of the file. So a new weights hash, server version, window, ladder or
    route id each give a new id. `tools` are the entries, each with its
    spec, class, cap and every flag, so a tool that now saves the copy
    first gives a new id. `tool_settings` is the settings file's
    section for the tools, and `wall` the executor's record of its wall, so
    a new version of the system or a moved work folder each give a new id.
    `kept_here` is the run's own flag, so a kept run never carries on a run
    that was not kept here, nor the other way. `context` is the context
    settings, and `own_files` a pair of a path and a SHA-256 for each file
    of your own folder that was read and kept, sorted by path. So an edit
    to AGENTS.md or a skill, or a file moved from one skill to another,
    gives a new id. `policy` is the settings file's policy, every rule with
    every field in the order of the file, so a changed rule gives a new id.
    `memory` is the whole `[memory]` table. What memory holds is not in
    it, since it changes many times a day: each session records the index
    it got instead. `sub_runs` is the `[sub_runs]` table, and `offered`
    the kinds of sub-run a run may start, since each gives the model a
    tool. A kind's own row is hashed into its child's id, not this one.
    `browser` is the whole `[browser]` section with its sites, where its
    programs are and the networks its guard refuses included, as the
    tools' settings include their folders. It is left out when there is
    none, so a config with no browser keeps the id it had before there
    was one.
    `connector_sets` are the sets a run may load, each with
    its about and its tools, so a new review that moves a row to another
    set gives a new id; each tool's entry is in `tools`. `preloaded_sets`
    names those a run starts with loaded. With no sets the two parts are
    left out, so the settings of a run with none keep the id they had
    before there were sets. `check` is the check that judges the run, with
    its hash, so a job's run is never carried on under another check, nor
    another version of it. `max_repairs` is how many repairs a failed check
    may start, so a run never carries on one that would hold its reply
    under another rule. `fixed_texts` are the texts the code puts in every
    front, the same under any settings, so a new code revision that changes
    them gives a new id, and a run open at the upgrade is ended rather than
    carried on under texts it did not start with. `screen` is the `[screen]`
    table, hashed only when it is not the default, so every id from before
    the screen existed stays as it was.

    A run saves it when it starts, so a run found open under other settings
    after a restart is ended and not carried on. The saved form is hashed,
    and not the canonical one, because a tool's schema may hold a number
    with a decimal point, which the canonical form refuses.
    """
    hashed: dict[str, object] = {
        "models": models,
        "routes": routes,
        "run": run,
        "tools": [_hashed_entry(entry) for entry in tools],
        "tool_settings": tool_settings,
        "wall": wall,
        # The name it was first hashed under, so no id from before changes.
        "private": kept_here,
        "context": context,
        "own_files": own_files,
        "policy": policy,
        "memory": memory,
        "sub_runs": sub_runs,
        "offered": offered,
        "check": check,
        "max_repairs": max_repairs,
        "fixed_texts": fixed_texts,
    }
    if browser is not None:
        hashed["browser"] = browser
    if connector_sets:
        hashed["connector_sets"] = [_hashed_set(each) for each in connector_sets]
    if preloaded_sets:
        hashed["preloaded_sets"] = preloaded_sets
    if screen != DEFAULT_SCREEN:
        hashed["screen"] = screen
    text = saved_json(hashed)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _hashed_set(granted: GrantedSet) -> object:
    # What you call an account and which is the main one are not hashed: a new
    # name must not end a run that is open.
    return {
        "name": granted.name,
        "about": granted.about,
        "tools": granted.tools,
        "reach": granted.reach,
        "answers": granted.answers,
        "always_ask": granted.always_ask,
        "service": granted.whose.service,
        "use": granted.whose.use,
    }


def _hashed_entry(entry: ToolEntry) -> JsonValue:
    # `checked_first` came after ids were first given, so it is hashed only
    # when it is on: the id of settings whose tools are not checked first
    # stays as it was. So are `sends` and `sheet_into`, only for a tool that has
    # them. `beside_others` and `in_work_folder` are never hashed: they change how
    # long a run waits, and nothing a model is given or a rule reads.
    # The fields of a tool's schema are hashed in their order, since a model reads
    # and writes them in it.
    plain = to_plain(entry)
    if isinstance(plain, dict):
        plain["spec"] = json_in_order(entry.spec)
        del plain["beside_others"]
        del plain["in_work_folder"]
        if not entry.checked_first:
            del plain["checked_first"]
        if entry.sends is None:
            del plain["sends"]
        if entry.sheet_into is None:
            del plain["sheet_into"]
    return plain
