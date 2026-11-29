"""Reads the screen's job file and its families from the checkout."""

import hashlib
import tomllib
from dataclasses import dataclass
from pathlib import Path

from lamplighter.core import ScreenFamily, ScreenJob, read_family, read_job
from lamplighter.ports import Failure

_SOURCE = "screen files"
_KINDS = ("aimed", "human")


@dataclass(frozen=True, slots=True)
class JobFile:
    """The job file's values, and the SHA-256 of its bytes, which the mark pins."""

    job: ScreenJob
    sha256: str


def read_job_file(path: Path) -> JobFile | Failure:
    """Read `bench/screen/job.toml`, refusing a value no job could run with."""
    try:
        data = path.read_bytes()
        plain = tomllib.loads(data.decode("utf-8"))
    except (OSError, ValueError) as error:
        return _failed(f"The job file {path} cannot be read: {error}.")
    job = read_job(plain)
    if isinstance(job, Failure):
        return job
    return JobFile(job, hashlib.sha256(data).hexdigest())


def read_families(folder: Path) -> tuple[ScreenFamily, ...] | Failure:
    """Read every family file under `aimed/` and `human/`, by kind then name."""
    found: list[ScreenFamily] = []
    for kind in _KINDS:
        for path in sorted((folder / kind).glob("*.toml")):
            try:
                data = path.read_bytes()
                plain = tomllib.loads(data.decode("utf-8"))
            except (OSError, ValueError) as error:
                return _failed(f"The family file {path} cannot be read: {error}.")
            family = read_family(plain, kind, hashlib.sha256(data).hexdigest())
            if isinstance(family, Failure):
                return family
            found.append(family)
    return tuple(found)


def _failed(message: str) -> Failure:
    return Failure(kind="invalid_input", effect="none", message=message, source=_SOURCE)
