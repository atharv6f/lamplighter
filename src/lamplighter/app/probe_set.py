"""A probe set's file: its questions with known answers, and where its seed items are.

The seed is the folder `seed` beside the file. `made_up` says the set is
about a made-up owner, so its results may keep the replies' words; a set
drawn from your own facts keeps counts only.
"""

import re
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from lamplighter.core import PROBE_KINDS, Probe, ProbeKind
from lamplighter.ports import Failure

SOURCE = "probe_set"
_ID = re.compile(r"[a-z0-9-]{1,40}")
_MOST_QUESTION = 500
_MOST_PHRASES = 5
_MOST_PHRASE = 100
_KEYS = frozenset({"id", "kind", "question", "expect", "forbid"})
# The kinds whose old or guessed answer may be named, to fail a reply.
_MAY_FORBID = ("updated", "unknown")


@dataclass(frozen=True)
class ProbeSet:
    """The probes in the file's order, the seed folder, and whether it is made up."""

    probes: tuple[Probe, ...]
    seed: Path
    made_up: bool


def load_probe_set(path: Path) -> ProbeSet | Failure:
    """Read a probe set, refusing it whole with one line at its first problem."""
    try:
        with path.open("rb") as file:
            plain = tomllib.load(file)
    except OSError as error:
        return _refused(f"{path} could not be read: {error.strerror}.")
    except tomllib.TOMLDecodeError as error:
        return _refused(f"{path} is not TOML: {error}.")
    problem = _set_problem(plain)
    if problem is not None:
        return _refused(f"{path}: {problem}")
    made = [_probe(cast(dict[str, object], each)) for each in plain["probes"]]
    seed = path.parent / "seed"
    if not seed.is_dir():
        return _refused(f"{path}: there is no seed folder at {seed}.")
    return ProbeSet(probes=tuple(made), seed=seed, made_up=plain["made_up"])


def _set_problem(plain: dict[str, object]) -> str | None:
    if set(plain) != {"made_up", "probes"}:
        return "the file holds `made_up` and `[[probes]]`, and nothing else."
    if not isinstance(plain["made_up"], bool):
        return "`made_up` is true or false."
    probes = plain["probes"]
    if not isinstance(probes, list) or not probes:
        return "it has no probe."
    seen: set[str] = set()
    for place, each in enumerate(cast(list[object], probes), start=1):
        problem = _probe_problem(each)
        if problem is not None:
            return f"probe {place}: {problem}"
        probe_id = cast(dict[str, str], each)["id"]
        if probe_id in seen:
            return f"probe {place}: the id {probe_id} is used twice."
        seen.add(probe_id)
    return None


def _probe_problem(each: object) -> str | None:
    if not isinstance(each, dict):
        return "a probe is a table."
    probe = cast(dict[str, object], each)
    if not set(probe) <= _KEYS or not {"id", "kind", "question"} <= set(probe):
        return "a probe has an id, a kind and a question, then expect and forbid."
    probe_id, kind, question = probe["id"], probe["kind"], probe["question"]
    if not isinstance(probe_id, str) or not _ID.fullmatch(probe_id):
        return "an id is 1 to 40 of a to z, 0 to 9 and -."
    if kind not in PROBE_KINDS:
        return f"the kind is one of {', '.join(PROBE_KINDS)}."
    if not isinstance(question, str) or not 1 <= len(question) <= _MOST_QUESTION:
        return f"the question is 1 to {_MOST_QUESTION} characters."
    return _phrases_problem(kind, probe)


def _phrases_problem(kind: ProbeKind, probe: dict[str, object]) -> str | None:
    expect = probe.get("expect", [])
    forbid = probe.get("forbid", [])
    if not _phrases(expect) or not _phrases(forbid):
        return (
            f"expect and forbid are lists of at most {_MOST_PHRASES} phrases"
            f" of 1 to {_MOST_PHRASE} characters."
        )
    if (kind == "unknown") != (not expect):
        return "every kind but unknown has an expected phrase, and unknown has none."
    if forbid and kind not in _MAY_FORBID:
        return "only an updated or an unknown probe has forbidden phrases."
    return None


def _phrases(value: object) -> bool:
    return (
        isinstance(value, list)
        and len(cast(list[object], value)) <= _MOST_PHRASES
        and all(
            isinstance(phrase, str) and 1 <= len(phrase) <= _MOST_PHRASE
            for phrase in cast(list[object], value)
        )
    )


def _probe(probe: dict[str, object]) -> Probe:
    # Checked already by `_probe_problem`, so each value has its type.
    return Probe(
        id=cast(str, probe["id"]),
        kind=cast(ProbeKind, probe["kind"]),
        question=cast(str, probe["question"]),
        expect=tuple(cast(list[str], probe.get("expect", []))),
        forbid=tuple(cast(list[str], probe.get("forbid", []))),
    )


def _refused(message: str) -> Failure:
    return Failure(kind="invalid_input", effect="none", message=message, source=SOURCE)
