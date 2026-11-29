"""The `propose_job` tool: adds one job to jobs.toml, after your yes.

The file is written whole and renamed over the old one, so a kill leaves
the old file or the new one. The new text is read back and compared
before it is saved, so a brief that closed its own string cannot slip a
second job in.
"""

import math
import tomllib
from pathlib import Path

from lamplighter.adapters.drive import replace_flushed
from lamplighter.ports import (
    Failure,
    JobLedger,
    JobLimits,
    JsonObject,
    JsonValue,
    Plan,
    ToolEntry,
    ToolResult,
    ToolSpec,
    read_jobs_file,
)

PROPOSE_JOB = "propose_job"
NO_ZONE = (
    "No time zone is set. Run lamplighter telegram pair, or write jobs.toml by hand."
)
NOT_AS_WRITTEN = "jobs.toml: the new job did not read back as it was written."
NOT_WRITABLE = (
    "A job holds only text, numbers, true or false, and lists of text."
    " Give its fields as those."
)
_JOBS_FILE = "jobs.toml"
_PROBE_KIND = "job_in_file"
# A result is short, so this is room enough.
_OUTPUT_CAP = 2_000
# The keys of a job you may give, in the order of the file's table.
_KEYS = (
    "id",
    "times",
    "days",
    "every_minutes",
    "once",
    "brief",
    "channel",
    "private",
    "outside",
    "catch_up_hours",
    "wait_hours",
    "max_steps",
    "max_seconds",
    "max_dollars",
)
_WHOLE = {"type": "integer"}
_SCHEMA: JsonObject = {
    "type": "object",
    "properties": {
        "id": {
            "type": "string",
            "description": "1 to 40 of a-z, 0-9 and -, starting with a letter."
            " Never one used before.",
        },
        "times": {
            "type": "array",
            "description": "Local times HH:MM it runs at. Give one of times,"
            " every_minutes and once.",
        },
        "days": {
            "type": "array",
            "description": "Only with times: days of mon, tue, wed, thu, fri,"
            " sat, sun. Every day when left out.",
        },
        "every_minutes": {**_WHOLE, "description": "Divides 1440, at least 5."},
        "once": {"type": "string", "description": "YYYY-MM-DD HH:MM, local."},
        "brief": {"type": "string", "description": "What the run is to do."},
        "channel": {"type": "string", "enum": ["telegram", "terminal"]},
        "private": {
            "type": "boolean",
            "description": "This session's own private mark. True needs the"
            " terminal channel.",
        },
        "outside": {
            "type": "boolean",
            "description": "True when this session has read text from outside.",
        },
        "catch_up_hours": _WHOLE,
        "wait_hours": _WHOLE,
        "max_steps": _WHOLE,
        "max_seconds": _WHOLE,
        "max_dollars": {"type": "number"},
    },
    "required": ["id", "brief", "private", "outside"],
    "additionalProperties": False,
}
_SPEC = ToolSpec(
    PROPOSE_JOB,
    "Set up a job that runs on its own at the times given, with this brief."
    " You are asked for a yes first, and the job is saved in jobs.toml.",
    _SCHEMA,
)


class JobProposals:
    """The one tool that proposes a job. Satisfies ToolProvider.

    `store` is the store's folder, which holds jobs.toml. `zone` starts a
    file that does not exist yet, and None means no zone is known.
    """

    def __init__(
        self, store: Path, zone: str | None, limits: JobLimits, ledger: JobLedger
    ) -> None:
        """Write to the jobs file in `store`, read the ids used from `ledger`."""
        self._file = store / _JOBS_FILE
        self._zone = zone
        self._limits = limits
        self._ledger = ledger

    def list_tools(self) -> tuple[ToolEntry, ...]:
        """Give the tool's entry: a change that cannot be undone, which stands."""
        return (
            ToolEntry(
                _SPEC,
                "irreversible",
                _OUTPUT_CAP,
                taints=False,
                outward=False,
                outside=False,
                standing=True,
            ),
        )

    def target(self, name: str, arguments: JsonObject) -> str:
        """Give `job:<id>`."""
        del name
        return f"job:{arguments.get('id')}"

    async def call(self, name: str, arguments: JsonObject) -> ToolResult | Failure:
        """Refuse: the tool is a change, which is planned and applied."""
        del arguments
        return ToolResult(f"{name} is not a read.", is_error=True, effect="none")

    async def plan(
        self, name: str, arguments: JsonObject
    ) -> Plan | ToolResult | Failure:
        """Give the job's target, and a probe that finds its id in the file."""
        probe: JsonObject = {
            "kind": _PROBE_KIND,
            "path": str(self._file),
            "id": str(arguments.get("id")),
        }
        return Plan(target=self.target(name, arguments), probe=probe, undo=None)

    async def apply(
        self, name: str, arguments: JsonObject, plan: Plan
    ) -> ToolResult | Failure:
        """Add the job to the file, or change nothing and say why."""
        del name, plan
        job_id = str(arguments.get("id"))
        old = self._old_text()
        if isinstance(old, ToolResult):
            return old
        in_force = read_jobs_file(old.encode("utf-8"), self._limits)
        if isinstance(in_force, Failure):
            # A job is added only to a file that reads as the service reads it.
            return _refused(in_force.message)
        used = await self._used({job.id for job in in_force.jobs}, job_id)
        if used is not None:
            return used
        new = _with_job(old, arguments)
        if new is None:
            return _refused(NOT_WRITABLE)
        problem = self._problem(old, new, arguments)
        if problem is not None:
            return _refused(problem)
        try:
            replace_flushed(self._file, new.encode("utf-8"))
        except OSError as error:
            return Failure(
                kind="unavailable",
                effect="unknown",
                message=f"jobs.toml could not be written: {error.strerror}.",
                source=PROPOSE_JOB,
            )
        return ToolResult(
            f"Saved job {job_id}. The service runs it from its next tick, and"
            " lamplighter jobs list shows its next time.",
            is_error=False,
            effect="done",
        )

    async def check(self, probe: JsonObject) -> bool | None:
        """Say whether the probe's job is in the file, or None for another probe."""
        if probe.get("kind") != _PROBE_KIND or probe.get("path") != str(self._file):
            return None
        try:
            data = self._file.read_bytes()
        except FileNotFoundError:
            return False
        except OSError:
            return None
        read = read_jobs_file(data, self._limits)
        if isinstance(read, Failure):
            # A file that does not read cannot say whether the job is in it.
            return None
        return probe.get("id") in {job.id for job in read.jobs}

    def _old_text(self) -> str | ToolResult:
        # The file as it is, or a new one's first lines in the zone known.
        try:
            return self._file.read_text("utf-8")
        except FileNotFoundError:
            if self._zone is None:
                return _refused(NO_ZONE)
            return f"v = 1\nzone = {_string(self._zone)}\n"
        except (OSError, UnicodeDecodeError) as error:
            return _refused(f"jobs.toml could not be read: {error}.")

    async def _used(
        self, in_file: set[str], job_id: str
    ) -> ToolResult | Failure | None:
        # An id is never used again, so a new job never takes an old one's
        # rows in the ledger.
        newest = await self._ledger.newest_due()
        if isinstance(newest, Failure):
            return newest
        if job_id in in_file or job_id in newest:
            return _refused(f"The id {job_id} was used before. Pick a new one.")
        return None

    def _problem(self, old: str, new: str, arguments: JsonObject) -> str | None:
        read = read_jobs_file(new.encode("utf-8"), self._limits)
        if isinstance(read, Failure):
            return read.message
        # Both read as TOML: the old file was checked, and the new one just now.
        before, after = tomllib.loads(old), tomllib.loads(new)
        proposed = {key: arguments[key] for key in _KEYS if key in arguments}
        jobs_before: list[object] = list(before.get("jobs", []))
        same_top = _top(before) == _top(after)
        if not same_top or after.get("jobs") != [*jobs_before, proposed]:
            return NOT_AS_WRITTEN
        return None


def _with_job(old: str, arguments: JsonObject) -> str | None:
    # None when a value is of a kind no job holds, which the schema's check
    # lets through inside a list.
    lines = ["[[jobs]]"]
    for key in _KEYS:
        if key in arguments:
            written = _value(arguments[key])
            if written is None:
                return None
            lines.append(f"{key} = {written}")
    # The newline ends the old file's last line, or leaves a blank one.
    return f"{old}\n" + "\n".join(lines) + "\n"


def _value(value: JsonValue) -> str | None:
    # Written as TOML writes it, or None for a kind a job never holds.
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return repr(value) if math.isfinite(value) else None
    if isinstance(value, str):
        return _string(value)
    if isinstance(value, list):
        # Only times and days are lists, and both hold text.
        texts = [item for item in value if isinstance(item, str)]
        if len(texts) != len(value):
            return None
        return "[" + ", ".join(_string(text) for text in texts) + "]"
    return None


def _string(text: str) -> str:
    # A TOML basic string: the quote, the backslash and each control
    # character escaped, and nothing else changed.
    escaped: list[str] = []
    for char in text:
        if char in ('"', "\\"):
            escaped.append(f"\\{char}")
        elif ord(char) < 0x20 or ord(char) == 0x7F:
            escaped.append(f"\\u{ord(char):04X}")
        else:
            escaped.append(char)
    return '"' + "".join(escaped) + '"'


def _top(table: dict[str, object]) -> dict[str, object]:
    return {key: value for key, value in table.items() if key != "jobs"}


def _refused(text: str) -> ToolResult:
    return ToolResult(text, is_error=True, effect="none")
