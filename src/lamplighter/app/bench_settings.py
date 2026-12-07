"""Loads the bench's own settings, its two rules and the pinned Harbor version."""

import dataclasses
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from lamplighter.app.git_output import git_output
from lamplighter.bench import GateRule, gate_rule
from lamplighter.core import RolloutRule, rollout_rule
from lamplighter.ports import Failure, JsonValue, from_plain

SOURCE = "bench_settings"
# Where the rollout's rule is in the checkout, from its root.
ROLLOUT_RULE = "bench/rollout_rule.toml"


@dataclass(frozen=True, slots=True)
class BenchSettings:
    """What `bench/bench.toml` holds. None of it is part of a config id.

    `dir` holds the job folders and the ledger, with `~` filled in.
    `shell_path` is the PATH a command gets in a task's container.
    `run_set_max_micro_dollars` stops a run set of the gate's tasks, and
    `tier_run_set_max_micro_dollars` one of a tier's.
    """

    dir: str
    shell_path: str
    run_set_max_micro_dollars: int
    tier_run_set_max_micro_dollars: int
    concurrent_trials: int


def load_bench_settings(path: Path, home: Path) -> BenchSettings | Failure:
    """Read the bench settings, with `~` in `dir` filled in from `home`.

    A file that cannot be read, is not TOML, lacks a setting or has one
    more, or holds a count below 1, is `invalid_input`.
    """
    plain = _toml(path)
    if isinstance(plain, Failure):
        return plain
    try:
        settings = from_plain(BenchSettings, plain)
    except ValueError as error:
        return _refused(f"{path} does not have the expected form: {error}.")
    counts = (
        settings.run_set_max_micro_dollars,
        settings.tier_run_set_max_micro_dollars,
        settings.concurrent_trials,
    )
    if min(counts) < 1:
        return _refused(
            f"{path}: the stops and the trials at a time must be 1 or more."
        )
    if settings.dir.startswith("~/"):
        return dataclasses.replace(settings, dir=str(home / settings.dir[2:]))
    if not settings.dir.startswith("/"):
        return _refused(f"{path}: dir must start with ~/ or /, not {settings.dir!r}.")
    return settings


def read_rule(path: Path) -> GateRule | Failure:
    """Read the gate's rule from its file, with the checks of `gate_rule`."""
    plain = _toml(path)
    return plain if isinstance(plain, Failure) else gate_rule(plain)


def read_rollout_rule(path: Path) -> RolloutRule | Failure:
    """Read the rollout's rule from its file, with the checks of `rollout_rule`."""
    plain = _toml(path)
    return plain if isinstance(plain, Failure) else rollout_rule(plain)


@dataclass(frozen=True, slots=True)
class RolloutGuard:
    """What the guard of a gate is read by: its groups and its margin."""

    groups: tuple[str, ...]
    margin: int


def rollout_guard_at(root: Path, revision: str) -> RolloutGuard | Failure:
    """Read the guard's groups and margin from the rollout rule of commit `revision`.

    Only those two keys are read, so a rule written before another key was
    added or renamed still reads.
    """
    data = git_output(root, "show", f"{revision}:{ROLLOUT_RULE}")
    if data is None:
        return _refused(f"git could not read {ROLLOUT_RULE} of {revision}.")
    try:
        plain = tomllib.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
        return _refused(f"{ROLLOUT_RULE} of {revision} is not TOML: {error}.")
    groups, margin = plain.get("guard_groups"), plain.get("guard_margin")
    # A bool is an int in Python, and no margin is a bool.
    if not isinstance(margin, int) or isinstance(margin, bool) or margin < 1:
        return _refused(
            f"{ROLLOUT_RULE} of {revision} has no guard_margin of 1 or more."
        )
    items = cast(list[object], groups) if isinstance(groups, list) else None
    named = [g for g in items or () if isinstance(g, str)]
    if items is None or len(named) != len(items):
        return _refused(f"{ROLLOUT_RULE} of {revision} has no list of guard_groups.")
    return RolloutGuard(tuple(named), margin)


def harbor_version(lock: Path) -> str | Failure:
    """Give the version of Harbor that the bench's lock file pins."""
    plain = _toml(lock)
    if isinstance(plain, Failure):
        return plain
    packages = plain.get("package") if isinstance(plain, dict) else None
    found = [
        package.get("version")
        for package in (packages if isinstance(packages, list) else [])
        if isinstance(package, dict) and package.get("name") == "harbor"
    ]
    if len(found) != 1 or not isinstance(found[0], str):
        return _refused(f"{lock} does not pin one version of harbor.")
    return found[0]


def _toml(path: Path) -> JsonValue | Failure:
    try:
        with path.open("rb") as file:
            return tomllib.load(file)
    except OSError as error:
        return _refused(f"{path} could not be read: {error.strerror}.")
    except tomllib.TOMLDecodeError as error:
        return _refused(f"{path} is not TOML: {error}.")


def _refused(message: str) -> Failure:
    return Failure(kind="invalid_input", effect="none", message=message, source=SOURCE)
