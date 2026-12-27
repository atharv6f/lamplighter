"""The `propose_job` tool: adds one job to jobs.toml, after your yes.

The file is written whole and renamed over the old one, so a kill leaves
the old file or the new one. The new text is read back and compared
before it is saved, so a brief that closed its own string cannot slip a
second job in. A chat and the service that propose at once take turns
on a lock beside the file, so neither saves over the other's job.

A job may bring its check and its wake test as scripts. Each is shown
whole in the question, so one that holds a character that does not show
as itself there is refused, and nothing is written. After your yes each
is linked into the checks folder under its name, which never writes over
another script, and only then is the job saved.

A job names the connected accounts it uses by their names, as `gmail`, or
`Gmail: Work` where the app has several.
The file holds each one's tools as they are at your yes, so a tool the
account gets later is not the job's until you change the job.

A job may name one skill its runs work by, which must be in use when the
question is put and still when you say yes.
"""

import fcntl
import os
import tomllib
from collections.abc import Awaitable, Callable, Mapping, Sequence
from pathlib import Path
from typing import Literal, cast

from lamplighter.adapters.drive import flush_folder, replace_flushed, write_flushed
from lamplighter.ports import (
    MOST_SCRIPT_BYTES,
    CodeRepos,
    Failure,
    JobLedger,
    JsonObject,
    JsonValue,
    Plan,
    ToolEntry,
    ToolResult,
    ToolSpec,
    hidden_character,
    is_check_name,
    job_json,
    read_jobs_file,
    toml_string,
    toml_value,
)

PROPOSE_JOB = "propose_job"
NO_ZONE = (
    "No time zone is set. Run lamplighter telegram pair, or write jobs.toml by hand."
)
NOT_AS_WRITTEN = "jobs.toml: the new job did not read back as it was written."
OLD_FILE_PROBLEM = (
    "jobs.toml has a problem, so no job can be added until it is fixed."
    " lamplighter jobs check on the Mac shows it."
)
NOT_WRITABLE = (
    "A job holds only text, numbers, true or false, and lists of text."
    " Give its fields as those."
)
ADDED_SINCE = (
    "A check named {name} was added after this was proposed. Nothing was saved."
)
NO_PHONE = "No phone is paired, so a job can only reply on this Mac. Leave out channel."
DAYS_UNSAID = (
    "Say which days it runs on: give days with times, all seven for every day."
)
NO_SUCH_ACCOUNT = "No account named {name} is connected. The connected ones: {others}."
PRIVATE_STAYS = (
    "This chat is private, so its job can only reply on this Mac. Leave out channel."
)
SAME_NAME = "The check and the wake test need names of their own."
_JOBS_FILE = "jobs.toml"
_CHECKS_FOLDER = "checks"
# The two keys whose value is a script, written to the checks folder and
# named in the file.
_SCRIPT_KEYS = ("check", "wake_test")
_ACCOUNTS = "accounts"
_ACCOUNT_TOOLS = "connector_tools"
_SKILL = "skill"
_PROBE_KIND = "job_in_file"
# A result is short, so this is room enough.
_OUTPUT_CAP = 2_000
# The keys of a job the tool writes, in the order of the file's table. The
# harness puts in `private`, `outside` and `from_chat`, the marks of the
# session.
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
    "check",
    "wake_test",
    "wake_on_change",
    _ACCOUNT_TOOLS,
    _SKILL,
    "from_chat",
)
_WHOLE = {"type": "integer"}
_SCRIPT_NAME = "1 to 40 of a-z, 0-9 and -, starting with a letter, and not claims."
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
            "description": "Local times HH:MM it runs at, such as 08:30, given"
            " with days. Give one of times, every_minutes and once.",
        },
        "days": {
            "type": "array",
            "description": "Needed with times, and only then: days of mon, tue,"
            " wed, thu, fri, sat, sun. All seven for every day.",
        },
        "every_minutes": {**_WHOLE, "description": "Divides 1440, at least 5."},
        "once": {"type": "string", "description": "YYYY-MM-DD HH:MM, local."},
        "brief": {"type": "string", "description": "What the run is to do."},
        # Required, so that a model says none rather than forgets: a job
        # without its account runs, and can't do what it is for.
        _ACCOUNTS: {
            "type": "array",
            "description": "The connected accounts the brief needs, such as"
            " gmail for open_gmail, or [] for none. Of two of one app, each has a name,"
            " such as Gmail: Work. A run can use no other.",
        },
        _SKILL: {
            "type": "string",
            "description": "The skill each run works by, named as in your list,"
            " when the job is that skill's work or the person names it. Left"
            " out for none.",
        },
        "channel": {
            "type": "string",
            "enum": ["telegram", "terminal"],
            "description": "Where its replies go: telegram is their phone,"
            " terminal this Mac. Left out, the phone if it can get them.",
        },
        "catch_up_hours": _WHOLE,
        "wait_hours": _WHOLE,
        "max_steps": _WHOLE,
        "max_seconds": _WHOLE,
        "max_dollars": {"type": "number"},
        "check": {
            "type": "object",
            "description": "A script that judges each run: exit 0 passes, 1"
            " fails. Left out, the run is judged by what its tools did.",
            "properties": {
                "name": {"type": "string", "description": _SCRIPT_NAME},
                "script": {"type": "string", "description": "A bash script."},
            },
            "required": ["name", "script"],
            "additionalProperties": False,
        },
        "wake_test": {
            "type": "object",
            "description": "A script run before each time: exit 0 runs the job,"
            " 1 skips it as nothing new. Not with wake_on_change.",
            "properties": {
                "name": {"type": "string", "description": _SCRIPT_NAME},
                "script": {"type": "string", "description": "A bash script."},
            },
            "required": ["name", "script"],
            "additionalProperties": False,
        },
        "wake_on_change": {
            "type": "array",
            "description": "1 to 5 https:// pages: the job runs only when one"
            " changed since its last good run.",
        },
    },
    "required": ["id", "brief", _ACCOUNTS],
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

    `store` is the store's folder, which holds jobs.toml. `zone` gives the
    zone that starts a file that does not exist yet, as you set it now,
    and None means no zone is known. `phone_paired` says whether a job's
    replies can go to your phone. `account_tools(private)` gives the names
    of the tools of each account connected now, by what a private chat, or any
    other, calls the account.
    `skill_problem` says why no job can work by a skill, or None when one can.
    """

    def __init__(
        self,
        store: Path,
        zone: Callable[[], str | None],
        phone_paired: Callable[[], bool],
        account_tools: Callable[[bool], Mapping[str, Sequence[str]]],
        skill_problem: Callable[[str], Awaitable[str | Failure | None]],
        repos: CodeRepos,
        ledger: JobLedger,
    ) -> None:
        """Write to the jobs file in `store`, read the ids used from `ledger`."""
        self._file = store / _JOBS_FILE
        self._checks = store / _CHECKS_FOLDER
        self._lock = store / f"{_JOBS_FILE}.lock"
        self._zone = zone
        self._phone_paired = phone_paired
        self._account_tools = account_tools
        self._skill_problem = skill_problem
        self._repos = repos
        self._ledger = ledger
        # The ids whose apply has started and not ended, which `check`
        # cannot answer for yet.
        self._applying: set[str] = set()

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
                seen_by_others=False,
                standing=True,
            ),
        )

    def target(self, name: str, arguments: JsonObject) -> str:
        """Give `job:<id>`."""
        del name
        return f"job:{arguments.get('id')}"

    async def call(
        self, name: str, arguments: JsonObject, confirmed: str | None = None
    ) -> ToolResult | Failure:
        """Refuse: the tool is a change, which is planned and applied."""
        del arguments
        return ToolResult(f"{name} is not a read.", is_error=True, effect="none")

    async def plan(
        self, name: str, arguments: JsonObject
    ) -> Plan | ToolResult | Failure:
        """Give the job's target, and a probe that finds its id in the file.

        Replies to a phone that cannot get them, an account that is not
        connected, a skill that is not in use, a script that was not shown
        as itself, and one whose name another script has are refused here,
        before anything is written. So is a job the file could not take, for
        the reason the apply would give: nobody is asked for a yes that would
        do nothing.
        """
        unfit = self._unfit(arguments)
        if unfit is not None:
            return _refused(unfit)
        skill = arguments.get(_SKILL)
        if skill:
            unknown = await self._skill_problem(str(skill))
            if unknown is not None:
                return _refused(unknown) if isinstance(unknown, str) else unknown
        newest = await self._ledger.newest_due()
        if isinstance(newest, Failure):
            return newest
        new = self._file_with(arguments, newest)
        if isinstance(new, ToolResult):
            return new
        probe: JsonObject = {
            "kind": _PROBE_KIND,
            "path": str(self._file),
            "id": str(arguments.get("id")),
        }
        return Plan(
            target=self.target(name, arguments),
            probe=probe,
            undo=None,
            whole=self._job_as_saved(arguments, new),
        )

    def _job_as_saved(self, arguments: JsonObject, new: str) -> JsonObject:
        """Give the job as `new`, the file with it, holds it, its scripts whole.

        The job's JSON text has every field filled in and the file's zone,
        so the question shows each default the job would get.
        """
        read = read_jobs_file(new.encode("utf-8"), self._repos)
        assert not isinstance(read, Failure), read
        # The job is added at the file's end, so it is read last.
        job = read.jobs[-1]
        return {
            "job": job_json(job, read.zone),
            "check": _script_text(arguments, "check"),
            "first_look": _script_text(arguments, "wake_test"),
        }

    def _unfit(self, arguments: JsonObject) -> str | None:
        # Why the call can't be a job as it is given, or None.
        if _name_of(arguments, "check") == _name_of(arguments, "wake_test") != "":
            # One name is one file, which the job would name twice. The
            # same script as both is refused too: no job needs it.
            return SAME_NAME
        if "times" in arguments and "days" not in arguments:
            # The file reads this as every day, which the question would not
            # say: a job meant for Sundays would be saved for all seven.
            return DAYS_UNSAID
        nowhere = self._phone_problem(arguments)
        if nowhere is not None:
            return nowhere
        for key in _SCRIPT_KEYS:
            if key in arguments:
                problem = self._script_problem(key, arguments[key])
                if problem is not None:
                    return problem
        return None

    def _phone_problem(self, arguments: JsonObject) -> str | None:
        # Why the job cannot reply on the phone it asks for, or None.
        if arguments.get("channel") != "telegram":
            return None
        if arguments.get("private") is True:
            return PRIVATE_STAYS
        return None if self._phone_paired() else NO_PHONE

    def _account_problem(self, arguments: JsonObject) -> str | None:
        # Why the job cannot use the accounts it names, or None.
        connected = self._account_tools(arguments.get("private") is True)
        for name in _accounts_of(arguments):
            if name not in connected:
                others = ", ".join(sorted(connected)) or "none"
                return NO_SUCH_ACCOUNT.format(name=name, others=others)
        return None

    def _fields_of(self, arguments: JsonObject) -> JsonObject:
        # The job as the file holds it: each script by its name alone. A job
        # with no channel replies on the phone, so this Mac is written down
        # when the phone cannot get its replies. An account is written as
        # its tools, which are what the file and the job's runs go by.
        fields = {
            key: _script_of(value)[0] if key in _SCRIPT_KEYS else value
            for key, value in arguments.items()
        }
        connected = self._account_tools(arguments.get("private") is True)
        tools = {t for name in _accounts_of(arguments) for t in connected[name]}
        if tools:
            fields[_ACCOUNT_TOOLS] = list[JsonValue](sorted(tools))
        if not fields.get(_SKILL):
            # A model that means none may give an empty text.
            fields.pop(_SKILL, None)
        on_this_mac = arguments.get("private") is True or not self._phone_paired()
        if on_this_mac and "channel" not in fields:
            fields["channel"] = "terminal"
        return fields

    async def apply(
        self, name: str, arguments: JsonObject, plan: Plan, confirmed: str | None = None
    ) -> ToolResult | Failure:
        """Add the job to the file, or change nothing and say why."""
        del name, plan
        job_id = str(arguments.get("id"))
        self._applying.add(job_id)
        try:
            return await self._added(job_id, arguments)
        finally:
            self._applying.discard(job_id)

    async def check(self, probe: JsonObject) -> bool | None:
        """Say whether the probe's job is in the file, or None for another probe.

        None too while the job's apply is in flight, as the port asks.
        """
        mine = probe.get("kind") == _PROBE_KIND and probe.get("path") == str(self._file)
        if not mine or probe.get("id") in self._applying:
            return None
        try:
            data = self._file.read_bytes()
        except FileNotFoundError:
            return False
        except OSError:
            return None
        read = read_jobs_file(data, self._repos)
        if isinstance(read, Failure):
            # A file that does not read cannot say whether the job is in it.
            return None
        return probe.get("id") in {job.id for job in read.jobs}

    async def _added(self, job_id: str, arguments: JsonObject) -> ToolResult | Failure:
        # The ledger is read first, so nothing waits between the file's
        # read and its write, where a save of yours could be overwritten.
        newest = await self._ledger.newest_due()
        if isinstance(newest, Failure):
            return newest
        try:
            lock = os.open(self._lock, os.O_RDWR | os.O_CREAT, 0o600)
        except OSError as error:
            return Failure(
                kind="unavailable",
                effect="none",
                message=f"jobs.toml's lock could not be opened: {error.strerror}.",
                source=PROPOSE_JOB,
            )
        try:
            # Held from the file's read to its write, so a chat and the
            # service that propose at once take turns: neither saves over
            # the other's job, or links a script into the other's save. The
            # wait blocks the loop, but only for the other's few writes.
            fcntl.flock(lock, fcntl.LOCK_EX)
            return self._added_held(job_id, arguments, newest)
        finally:
            os.close(lock)

    def _added_held(
        self, job_id: str, arguments: JsonObject, newest: Mapping[str, str]
    ) -> ToolResult | Failure:
        # Looked at again: the file, the ids used and the accounts may have
        # changed while the question was open.
        new = self._file_with(arguments, newest)
        if isinstance(new, ToolResult):
            return new
        return self._saved(job_id, arguments, new)

    def _file_with(
        self, arguments: JsonObject, newest: Mapping[str, str]
    ) -> str | ToolResult:
        """Give the file's text with the job added, or why it can't be.

        `newest` holds every id that a run was ever due for.
        """
        job_id = str(arguments.get("id"))
        old = self._old_text()
        if isinstance(old, ToolResult):
            return old
        in_force = read_jobs_file(old.encode("utf-8"), self._repos)
        if isinstance(in_force, Failure):
            # A job is added only to a file that reads as the service reads
            # it. Its problem may name a private job, so it is not repeated.
            return _refused(OLD_FILE_PROBLEM)
        if job_id in {job.id for job in in_force.jobs} or job_id in newest:
            # An id is never used again, so a new job never takes an old
            # one's rows in the ledger.
            return _refused(f"The id {job_id} was used before. Pick a new one.")
        unknown = self._account_problem(arguments)
        if unknown is not None:
            return _refused(unknown)
        fields = self._fields_of(arguments)
        new = _with_job(old, fields)
        if new is None:
            return _refused(NOT_WRITABLE)
        problem = self._problem(old, new, fields)
        return new if problem is None else _refused(problem)

    def _saved(
        self, job_id: str, arguments: JsonObject, new: str
    ) -> ToolResult | Failure:
        # The scripts go first: a kill before the file is saved leaves a
        # check no job names, which is harmless and listed.
        linked = self._linked(arguments)
        if linked is not None:
            return linked
        try:
            replace_flushed(self._file, new.encode("utf-8"))
        except OSError as error:
            return _unwritten(f"jobs.toml could not be written: {error.strerror}.")
        # The file reads no channel as the phone. Said here, since a model that
        # wasn't told has promised Telegram with no phone paired.
        channel = self._fields_of(arguments).get("channel", "telegram")
        where = "their phone" if channel == "telegram" else "this Mac"
        return ToolResult(
            f"Saved job {job_id}. Its replies go to {where}. The service runs it"
            " from its next tick, and lamplighter jobs list shows its next time.",
            is_error=False,
            effect="done",
        )

    def _old_text(self) -> str | ToolResult:
        # The file as it is, byte for byte, or a new one's first lines in the
        # zone known. Bytes, not text mode, so no line ending is changed.
        try:
            data = self._file.read_bytes()
        except FileNotFoundError:
            zone = self._zone()
            if zone is None:
                return _refused(NO_ZONE)
            return f"v = 1\nzone = {toml_string(zone)}\n"
        except OSError as error:
            return _refused(f"jobs.toml could not be read: {error.strerror}.")
        try:
            return data.decode("utf-8")
        except UnicodeDecodeError:
            return _refused(OLD_FILE_PROBLEM)

    def _problem(self, old: str, new: str, fields: JsonObject) -> str | None:
        read = read_jobs_file(new.encode("utf-8"), self._repos)
        if isinstance(read, Failure):
            return read.message
        proposed = {key: fields[key] for key in _KEYS if key in fields}
        return None if added_as_written(old, new, proposed) else NOT_AS_WRITTEN

    def _script_problem(self, key: str, value: JsonValue) -> str | None:
        # Why a script may not be proposed as it is, or None.
        name, text = _script_of(value)
        if not is_check_name(name):
            return f"The {key}'s name must be named as an id is, and not claims."
        data = text.encode("utf-8")
        if not 1 <= len(data) <= MOST_SCRIPT_BYTES:
            return f"The {key}'s script must be 1 to {MOST_SCRIPT_BYTES:,} bytes."
        fault = hidden_character(text)
        if fault is not None:
            return f"The {key}'s script holds {fault}, which would not show."
        there = self._bytes_of(name)
        if isinstance(there, str):
            return there
        if there is not None and there != data:
            return f"A check named {name} is there already. Pick a new name."
        return None

    def _bytes_of(self, name: str) -> bytes | None | str:
        # The bytes of the check of this name, None when there is none, or
        # why they could not be read.
        try:
            return (self._checks / f"{name}.sh").read_bytes()
        except FileNotFoundError:
            return None
        except OSError as error:
            return f"The check {name} could not be read: {error.strerror}."

    def _linked(self, arguments: JsonObject) -> ToolResult | Failure | None:
        """Link each script into the checks folder under its name, or say why not.

        A link fails when the name is taken, so a script is never written
        over another. One with exactly these bytes counts as linked, as when
        a kill came after the link. When a name was taken since the plan,
        as by a check you added by hand, the links this call made are taken
        back, so a refusal leaves the folder as it found it.
        """
        made: list[Path] = []
        for key in _SCRIPT_KEYS:
            if key not in arguments:
                continue
            name, text = _script_of(arguments[key])
            path = self._checks / f"{name}.sh"
            try:
                linked = self._link(path, text.encode("utf-8"))
            except OSError as error:
                return _unwritten(
                    f"The check {name} could not be written: {error.strerror}."
                )
            if linked == "taken":
                return self._unlinked(made, name)
            if linked == "made":
                made.append(path)
        return None

    def _unlinked(self, made: list[Path], taken: str) -> ToolResult | Failure:
        # Take back this call's own links, then refuse, naming the check
        # whose name was taken.
        try:
            for path in made:
                path.unlink()
            flush_folder(self._checks)
        except OSError as error:
            return _unwritten(
                f"A check named {taken} was added after this was proposed,"
                f" and a new check could not be removed: {error.strerror}."
            )
        return _refused(ADDED_SINCE.format(name=taken))

    def _link(self, path: Path, data: bytes) -> Literal["made", "kept", "taken"]:
        # Whether the link was made, a script of these bytes was there, or
        # another script holds the name. Raises OSError when the drive
        # refuses.
        self._checks.mkdir(mode=0o700, parents=True, exist_ok=True)
        new = path.with_name(f".{path.name}.proposed")
        # A copy left by a kill after its link is the live script under
        # another name. Removed first, the copy is written on a new file,
        # so the live one is never opened to write.
        new.unlink(missing_ok=True)
        write_flushed(new, data)
        try:
            os.link(new, path)
        except FileExistsError:
            return "kept" if path.read_bytes() == data else "taken"
        finally:
            new.unlink()
        flush_folder(self._checks)
        return "made"


def added_as_written(old: str, new: str, proposed: JsonObject) -> bool:
    """Say whether `new` reads as `old` with exactly the proposed job added.

    Both must be TOML. The top level must be the same, and the jobs the old
    file's followed by one equal to `proposed`, so a brief that closed its
    own string and added a job or a key is caught before anything is saved.
    """
    before, after = tomllib.loads(old), tomllib.loads(new)
    jobs_before: list[object] = list(before.get("jobs", []))
    same_top = _top(before) == _top(after)
    return same_top and after.get("jobs") == [*jobs_before, proposed]


def _accounts_of(arguments: JsonObject) -> list[str]:
    # The schema's check lets through a list of anything, so a value that is
    # no text is read as one, which no account has for a name. A question put
    # before an update of Lamplighter may hold a call that names none.
    return [str(name) for name in cast(list[object], arguments.get(_ACCOUNTS, []))]


def _script_of(value: JsonValue) -> tuple[str, str]:
    # The schema's check lets through only an object of the two texts.
    if not isinstance(value, dict):
        raise ValueError("a script is given as its name and its text")
    name, text = value.get("name"), value.get("script")
    if not isinstance(name, str) or not isinstance(text, str):
        raise ValueError("a script is given as its name and its text")
    return name, text


def _script_text(arguments: JsonObject, key: str) -> str | None:
    # The script's text under this key, or None when the job has none.
    return _script_of(arguments[key])[1] if key in arguments else None


def _name_of(arguments: JsonObject, key: str) -> str:
    # The script's name under this key, or "" when the job has none.
    return _script_of(arguments[key])[0] if key in arguments else ""


def _with_job(old: str, arguments: JsonObject) -> str | None:
    # None when a value is of a kind no job holds, which the schema's check
    # lets through inside a list.
    lines = ["[[jobs]]"]
    for key in _KEYS:
        if key in arguments:
            written = toml_value(arguments[key])
            if written is None:
                return None
            lines.append(f"{key} = {written}")
    # The newline ends the old file's last line, or leaves a blank one.
    return f"{old}\n" + "\n".join(lines) + "\n"


def _top(table: dict[str, object]) -> dict[str, object]:
    return {key: value for key, value in table.items() if key != "jobs"}


def _unwritten(message: str) -> Failure:
    # A write the drive refused may have happened in part.
    return Failure(
        kind="unavailable", effect="unknown", message=message, source=PROPOSE_JOB
    )


def _refused(text: str) -> ToolResult:
    return ToolResult(text, is_error=True, effect="none")
