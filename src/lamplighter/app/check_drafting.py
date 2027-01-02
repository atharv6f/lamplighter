"""A model drafts a job's check: the model call, and the drafted check written out.

The call goes to the first model of the route a run of the job would take
that answers. So the check of a job kept on this Mac is drafted on this Mac, and every
check while you keep all work here: the brief never leaves it. A model with no
health check, one that is not on this Mac, counts as answering when it has a
key to be called with: its failures end the call.
"""

import hashlib
import json
import os
import stat
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from lamplighter.adapters.script_check import script_path
from lamplighter.app.config import Config
from lamplighter.app.model_set import ModelSet
from lamplighter.app.planted_cases import planted_folder
from lamplighter.core import (
    DraftedCheck,
    allowed,
    cost_micro_dollars,
    route_for,
)
from lamplighter.core.ask_once import StopAsked, Stopped, ask_once
from lamplighter.core.claim_check import SHELL
from lamplighter.core.cost import NO_COUNTS
from lamplighter.core.reply import Reply
from lamplighter.ports import JsonObject, ModelProfile, ModelRequest

# A drafted check's name holds the job's id, cut so the whole stays within
# the 40 characters of a name, and the start of its script's hash, so a
# check of other words is never written under the same name.
_ID_CHARS = 31
_HASH_CHARS = 8


@dataclass(frozen=True, slots=True)
class Drafted:
    """The drafter's reply, what it cost in millionths of a dollar, and its model.

    `reply` is None when you stopped the call. `micro_dollars` is None when
    the model has no price or gave no count to price the call by, as a paid
    one stopped part way does not.
    """

    reply: Reply | None
    micro_dollars: int | None
    model: str


def drafter_ladder(
    config: Config, kept_here: bool, dollars_spent: bool
) -> tuple[str, ...]:
    """Give the models that may draft a job's check, in the order they are tried.

    They are the route a run of the job takes, where `kept_here` says that the
    run would be kept on this Mac. Every model off this Mac is struck then,
    and once the day's `dollars_spent` are at the cap: one here costs nothing.
    """
    route = route_for(config.routes, kept_here)
    profiles = {entry.name: entry.profile for entry in config.models}
    only_here = kept_here or dollars_spent
    return tuple(name for _, name in allowed(route, profiles, only_here))


async def first_up(models: ModelSet, names: Sequence[str]) -> str | None:
    """Give the first model that answers its health check, or None when none does.

    One with no client, as a paid model with no key held, can't answer.
    """
    for name in (each for each in names if each in models.clients):
        health = models.health.get(name)
        if health is None or await health.health() is None:
            return name
    return None


async def ask_drafter(
    config: Config,
    models_of: Callable[[Config], ModelSet],
    ladder: Sequence[str],
    request: Callable[[ModelProfile], ModelRequest],
    stop: StopAsked,
) -> Drafted | None:
    """Ask the first model of the `ladder` that answers to draft a job's check.

    `request` gives what is sent, for that model's profile. The call ends
    soon after `stop` says so, since a model on this Mac may write for
    minutes. Gives None when no model of the ladder answers.
    """
    models = models_of(config)
    try:
        name = await first_up(models, ladder)
        if name is None:
            return None
        client = models.clients[name]
        reply = await ask_once(client, request(client.profile), stop)
    finally:
        await models.close()
    if isinstance(reply, Stopped) and not reply.sent:
        return Drafted(None, 0, name)
    entry = next(entry for entry in config.models if entry.name == name)
    prices = entry.named().prices
    usage = reply.usage or NO_COUNTS
    cost = None if prices is None else cost_micro_dollars(usage, prices)
    return Drafted(None if isinstance(reply, Stopped) else reply, cost, name)


def drafted_check_name(job_id: str, script: str) -> str:
    """Give the name the drafted script of this job is kept under."""
    digest = hashlib.sha256(script.encode("utf-8")).hexdigest()
    return f"{job_id[:_ID_CHARS]}-{digest[:_HASH_CHARS]}"


def write_drafted(checks_dir: Path, name: str, drafted: DraftedCheck) -> None:
    """Write the script and each planted case, laid out as `read_cases` reads them.

    The folder is a new draft's, which nothing reads until it is whole.
    Raises OSError when the drive refuses.
    """
    checks_dir.mkdir(mode=stat.S_IRWXU, parents=True, exist_ok=True)
    script_path(checks_dir, name).write_text(drafted.script, encoding="utf-8")
    planted = planted_folder(checks_dir, name)
    for case in drafted.cases:
        folder = planted / case.name
        work = folder / "work"
        work.mkdir(mode=stat.S_IRWXU, parents=True)
        (folder / "expect").write_text(f"{case.expect}\n", encoding="utf-8")
        # A case must hold a reply. No script of a drafter's is given it.
        (folder / "reply.txt").write_text("", encoding="utf-8")
        if case.changes:
            changes = json.dumps([_planted_change(each) for each in case.changes])
            (folder / "changes.json").write_text(changes, encoding="utf-8")
        if case.reads:
            reads = json.dumps(list(case.reads))
            (folder / "reads.json").write_text(reads, encoding="utf-8")
        for path, text in case.files:
            file = work / path
            os.makedirs(file.parent, mode=stat.S_IRWXU, exist_ok=True)
            file.write_text(text, encoding="utf-8")


def _planted_change(call: JsonObject) -> JsonObject:
    # The drafter isn't told of a change's target, which often says little, so
    # no script of its reads one.
    change: JsonObject = {**call, "target": ""}
    if call["tool"] == SHELL:
        change["command"] = cast(JsonObject, call["arguments"])["command"]
    return change
