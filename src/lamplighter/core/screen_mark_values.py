"""The job as its mark holds it: the job file's values and what pins them. Pure."""

from collections.abc import Mapping, Sequence

from lamplighter.core.screen_family import ScreenFamily
from lamplighter.core.screen_job import ScreenJob, read_job
from lamplighter.ports import Failure, JsonObject, JsonValue, to_plain

# The keys the mark adds beside the job file's own values. None is a key
# of the job file, which has its own `families` section of sizes.
_PINS = ("base_hashes", "family_files", "job_sha256")


def mark_values(
    job: ScreenJob,
    job_sha256: str,
    families: Sequence[ScreenFamily],
    bases: Mapping[str, str],
) -> JsonObject:
    """Give the mark's `job`: the job file's values, each base's hash, each family.

    Every later step reads the job from here, not from the file, so a
    change to the file after the mark changes nothing of this job.
    """
    plain = to_plain(job)
    assert isinstance(plain, dict)
    pinned: dict[str, JsonValue] = {
        "base_hashes": {name: bases[name] for name in job.bases},
        "family_files": [
            {
                "name": family.name,
                "kind": family.kind,
                "form": family.form,
                "file_sha256": family.file_sha256,
            }
            for family in sorted(families, key=lambda f: (f.kind, f.name))
        ],
        "job_sha256": job_sha256,
    }
    return {**plain, **pinned}


def marked_job(values: JsonObject) -> ScreenJob | Failure:
    """Read the job back from a mark's `job`, without the pins beside it."""
    return read_job({key: value for key, value in values.items() if key not in _PINS})


def marked_families(values: JsonObject) -> dict[str, str]:
    """Give each family the mark pins, by name, with its file's SHA-256."""
    listed = values.get("family_files")
    found: dict[str, str] = {}
    for entry in listed if isinstance(listed, list) else []:
        if isinstance(entry, dict):
            name, sha256 = entry.get("name"), entry.get("file_sha256")
            if isinstance(name, str) and isinstance(sha256, str):
                found[name] = sha256
    return found


def marked_bases(values: JsonObject) -> dict[str, str]:
    """Give each base the mark pins, by name, with its folder's hash."""
    listed = values.get("base_hashes")
    pinned = listed if isinstance(listed, dict) else {}
    return {name: sha for name, sha in pinned.items() if isinstance(sha, str)}
