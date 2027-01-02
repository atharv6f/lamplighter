"""The `propose_job` tool: sets up one job, after your yes.

The job is checked whole by the reader of every saved job before you are
asked, and again at your yes. It is saved in one transaction, which refuses an
id that any job had, so two chats that propose at once can't both take it.

A job may bring its check and its wake test as scripts. Each is shown
whole in the question, so one that holds a character that does not show
as itself there is refused, and nothing is written. After your yes each
is linked into the checks folder under its name, which never writes over
another script, and only then is the job saved.

Times of the day, and new email in a connected account, may start it.
A job names the connected accounts it uses by their names, as `gmail`, or
`Gmail: Work` where the app has several.
The job holds each one's tools as they are at your yes, so a tool the
account gets later is not the job's until you change the job.

A job may name places it may send to without asking, such as one Slack channel.
Each is looked up in its account before the question is put and again at your yes,
so the name you read is the one that place has.

A job may name one skill its runs work by, which must be in use when the
question is put and still when you say yes.
"""

import os
from collections.abc import Awaitable, Callable, Mapping, Sequence
from pathlib import Path
from typing import Literal, cast

from lamplighter.adapters.drive import flush_folder, write_flushed
from lamplighter.ports import (
    MOST_SCRIPT_BYTES,
    START_FIELDS,
    ArtifactHead,
    Clock,
    Failure,
    JobPut,
    JobStore,
    JsonObject,
    JsonValue,
    OnEmail,
    Plan,
    ScheduledJob,
    SendLine,
    ToolEntry,
    ToolResult,
    ToolSpec,
    hidden_character,
    is_check_name,
    job_from_fields,
    job_json,
    mail_accounts_named,
    micro_dollars,
    name_from_id,
    name_of_account,
    run_that_calls,
    send_places_schema,
    starts_asked,
    to_plain,
    utc_text,
)

PROPOSE_JOB = "propose_job"
NO_ZONE = (
    "No time zone is set, and a job's times are read in it. The person sets it in"
    " Settings."
)
ID_USED = "The id {} was used before. Pick a new one."
ADDED_SINCE = (
    "A check named {name} was added after this was proposed. Nothing was saved."
)
NO_PHONE = "No phone is paired, so a job can only reply on this Mac. Leave out channel."
DAYS_UNSAID = (
    "Say which days it runs on: give days with times, all seven for every day."
)
NO_SUCH_ACCOUNT = "No account named {name} is connected. The connected ones: {others}."
MAIL_STARTS_IT = "New email from {senders} in {account} starts it."
SAME_NAME = "The check and the wake test need names of their own."
_CHECKS_FOLDER = "checks"
# The two keys whose value is a script, written to the checks folder and
# named in the job.
_SCRIPT_KEYS = ("check", "wake_test")
_ACCOUNTS = "accounts"
_SKILL = "skill"
_SENDS = "sends"
_UNTIL = "until"
_PAGE = "page"
_PROBE_KIND = "job_saved"
# A result is short, so this is room enough.
_OUTPUT_CAP = 2_000
# The keys the call gives as the job holds them. The harness puts in
# `kept_here`, `outside` and `from_chat`, the marks of the session.
_AS_GIVEN = (
    "id",
    "channel",
    "kept_here",
    "outside",
    "catch_up_hours",
    "wait_hours",
    "max_steps",
    "max_seconds",
    "wake_on_change",
    "from_chat",
)
_WHOLE = {"type": "integer"}
_DAYS: JsonObject = {
    "type": "array",
    "description": "mon, tue, wed, thu, fri, sat, sun.",
}
# How a model gives a further start at times of the day, and one by new email.
# `change_job` takes both in the same form.
MORE_TIMES: JsonObject = {
    "type": "array",
    "description": "Further times on other days, such as 18:00 on fri beside"
    " 08:30 on every day.",
    "items": {
        "type": "object",
        "properties": {"times": {"type": "array"}, "days": _DAYS},
        "required": ["times", "days"],
        "additionalProperties": False,
    },
}
ON_EMAIL: JsonObject = {
    "type": "array",
    "description": "Starts the job when new email comes, looked for every 5"
    " minutes. All that is new goes to one run. The account must be one of"
    " accounts.",
    "items": {
        "type": "object",
        "properties": {
            "account": {
                "type": "string",
                "description": "A Gmail account, named as in accounts.",
            },
            "senders": {
                "type": "array",
                "description": "Only email from these: addresses, or domains such"
                " as larkspur.example. Never guess one: ask. [] for anyone.",
            },
        },
        "required": ["account", "senders"],
        "additionalProperties": False,
    },
}
_SCRIPT_NAME = "1 to 40 of a-z, 0-9 and -, starting with a letter, and not claims."
_SCHEMA: JsonObject = {
    "type": "object",
    "properties": {
        "id": {
            "type": "string",
            "description": "1 to 40 of a-z, 0-9 and -, starting with a letter."
            " Never one used before.",
        },
        "name": {
            "type": "string",
            "description": "What the person will call it, such as Morning brief,"
            " at most 60 characters. Left out, it is made from the id.",
        },
        "times": {
            "type": "array",
            "description": "Local times HH:MM it runs at, such as 08:30, given"
            " with days. An hour said with no am or pm is the one when people are"
            " up: at 1 is 13:00. Give one of times, every_minutes and once, or none"
            " when only on_email starts it.",
        },
        "days": {
            "type": "array",
            "description": "Needed with times, and only then: days of mon, tue,"
            " wed, thu, fri, sat, sun. All seven for every day.",
        },
        "every_minutes": {**_WHOLE, "description": "Divides 1440, at least 5."},
        "once": {"type": "string", "description": "YYYY-MM-DD HH:MM, local."},
        "more_times": MORE_TIMES,
        "on_email": ON_EMAIL,
        "brief": {
            "type": "string",
            # Without the example, one job in eight began with "It is Monday
            # morning.", and that was all its card said.
            "description": "What the run is to do. It begins with the work, and not"
            " with the day or the hour, such as: Tell the person which bills are due."
            " Their card shows that first sentence.",
        },
        # Required, so that a model says none rather than forgets: a job
        # without its account runs, and can't do what it is for.
        _ACCOUNTS: {
            "type": "array",
            "description": "The connected accounts the brief needs, such as"
            " gmail for open_gmail, or [] for none. Of two of one app, each has a name,"
            " such as Gmail: Work. A run can use no other.",
        },
        _SENDS: send_places_schema(
            "Places it may send to by itself, only when the person asked for that and"
            " named the place. Look each place up first, unless it is an email address."
            " Left out, they are asked about each message."
        ),
        _UNTIL: {
            "type": "string",
            "description": "What ends the job for good, when the person said so,"
            " such as: the parcel has arrived. Left out for a job that goes on.",
        },
        _SKILL: {
            "type": "string",
            "description": "The skill each run works by, named as in your list,"
            " when the job is that skill's work or the person names it. Left"
            " out for none.",
        },
        _PAGE: {
            "type": "string",
            "description": "The id of the page or sheet you made for this job, a-"
            " and 12 letters or digits, that each run keeps up to date. Left out"
            " when the job has none.",
        },
        "channel": {
            "type": "string",
            "enum": ["telegram"],
            "description": "telegram only when the person asks for its replies on"
            " their phone. Otherwise leave it out and don't ask: they come on this"
            " Mac.",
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
            " 1 skips it as nothing new. Not with wake_on_change or on_email.",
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
            " changed since its last good run. Not with on_email.",
        },
    },
    "required": ["id", "brief", _ACCOUNTS],
    "additionalProperties": False,
}
_SPEC = ToolSpec(
    PROPOSE_JOB,
    "Set up a job that goes on by itself at the times given, or when new email"
    " comes, with this brief. First do its work once in this chat, unless it was"
    " just done here, and write what came of it, so the person sees what they would"
    " get. Then call this in the same turn. Don't ask about details first: choose"
    " what is likely and say what you chose. They are asked for a yes, and can"
    " change it before.",
    _SCHEMA,
)


class JobProposals:
    """The one tool that proposes a job. Satisfies ToolProvider.

    `store` is the store's folder, which holds the checks folder, and `saved`
    keeps the jobs. `zone` gives the zone a job's times are read in, as you
    set it now, and None means no zone is known. `phone_paired` says whether a
    job's replies can go to your phone. `account_tools(kept_here)` gives the
    names of the tools of each account connected now, by what a kept chat,
    or any other, calls the account.
    `skill_problem(name, kept_here)` says why no job can work by a skill, or None when
    one can, for a job kept on this Mac or any other.
    `page_to_keep(id, kept_here)` gives the artifact that a job is to keep up to
    date, or says why it can't.
    `places(asked, accounts)` looks up the places a job may send to by itself, each in
    one of those accounts, and gives a line for each or why one can't be made.
    """

    def __init__(
        self,
        store: Path,
        saved: JobStore,
        zone: Callable[[], str | None],
        phone_paired: Callable[[], bool],
        account_tools: Callable[[bool], Mapping[str, Sequence[str]]],
        skill_problem: Callable[[str, bool], Awaitable[str | Failure | None]],
        page_to_keep: Callable[[str, bool], Awaitable[ArtifactHead | str | Failure]],
        places: Callable[
            [JsonValue, Mapping[str, Sequence[str]]],
            Awaitable[tuple[SendLine, ...] | str | Failure],
        ],
        clock: Clock,
    ) -> None:
        """Save jobs in `saved`, and their scripts under `store`."""
        self._store = store
        self._checks = store / _CHECKS_FOLDER
        self._saved = saved
        self._zone = zone
        self._phone_paired = phone_paired
        self._account_tools = account_tools
        self._skill_problem = skill_problem
        self._page_to_keep = page_to_keep
        self._places = places
        self._clock = clock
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
        """Give the job's target, and a probe that finds its id among the jobs.

        Replies to a phone that cannot get them, an account that is not
        connected, a skill that is not in use, a script that was not shown
        as itself, and one whose name another script has are refused here,
        before anything is written. So is a job that could not be saved, for
        the reason the apply would give: nobody is asked for a yes that would
        do nothing.
        """
        unfit = self._unfit(arguments)
        if unfit is not None:
            return _refused(unfit)
        skill = arguments.get(_SKILL)
        if skill:
            unknown = await self._skill_problem(
                str(skill), arguments.get("kept_here") is True
            )
            if unknown is not None:
                return _refused(unknown) if isinstance(unknown, str) else unknown
        job = await self._job_of(arguments)
        if not isinstance(job, ScheduledJob):
            return job
        page = None
        if job.keeps is not None:
            page = await self._page_to_keep(job.keeps, job.kept_here)
            if not isinstance(page, ArtifactHead):
                return _refused(page) if isinstance(page, str) else page
        return Plan(
            target=self.target(name, arguments),
            probe={"kind": _PROBE_KIND, "store": str(self._store), "id": job.id},
            undo=None,
            # The job's JSON text has every field filled in, so the question
            # shows each default the job would get.
            whole={
                "job": job_json(job),
                "check": _script_text(arguments, "check"),
                "first_look": _script_text(arguments, "wake_test"),
                "page": None if page is None else page.title,
            },
            said=_mail_words(job, self._account_tools(job.kept_here)),
        )

    def _unfit(self, arguments: JsonObject) -> str | None:
        # Why the call can't be a job as it is given, or None.
        if _name_of(arguments, "check") == _name_of(arguments, "wake_test") != "":
            # One name is one file, which the job would name twice. The
            # same script as both is refused too: no job needs it.
            return SAME_NAME
        if "times" in arguments and "days" not in arguments:
            # A start with no days is every day, which the question would not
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
        return None if self._phone_paired() else NO_PHONE

    def _account_problem(self, arguments: JsonObject) -> str | None:
        # Why the job cannot use the accounts it names, or None.
        connected = self._account_tools(arguments.get("kept_here") is True)
        for name in _accounts_of(arguments):
            if name not in connected:
                others = ", ".join(sorted(connected)) or "none"
                return NO_SUCH_ACCOUNT.format(name=name, others=others)
        return None

    async def _job_of(
        self, arguments: JsonObject
    ) -> ScheduledJob | ToolResult | Failure:
        """Give the job the call sets up, or why it can't be saved now."""
        zone = self._zone()
        if zone is None:
            return _refused(NO_ZONE)
        used = await self._saved.used_ids()
        if isinstance(used, Failure):
            return used
        job_id = str(arguments.get("id"))
        if job_id in used:
            # An id is never used again, so a new job never takes an old
            # one's rows in the ledger.
            return _refused(ID_USED.format(job_id))
        unknown = self._account_problem(arguments)
        if unknown is not None:
            return _refused(unknown)
        fields = self._fields_of(arguments, zone)
        if isinstance(fields, str):
            return _refused(fields)
        if arguments.get(_SENDS):
            connected = self._account_tools(arguments.get("kept_here") is True)
            its_own = {name: connected[name] for name in _accounts_of(arguments)}
            lines = await self._places(arguments[_SENDS], its_own)
            if not isinstance(lines, tuple):
                return _refused(lines) if isinstance(lines, str) else lines
            fields = {**fields, _SENDS: [to_plain(line) for line in lines]}
        job = job_from_fields(fields)
        return _refused(job) if isinstance(job, str) else job

    def _fields_of(self, arguments: JsonObject, zone: str) -> JsonObject | str:
        # The job as it is saved, or why it has no start or no such limit.
        connected = self._account_tools(arguments.get("kept_here") is True)
        given = {key: arguments[key] for key in START_FIELDS if key in arguments}
        named_starts = mail_accounts_named(given, connected)
        if isinstance(named_starts, str):
            return named_starts
        starts = starts_asked(named_starts)
        if isinstance(starts, str):
            return starts
        fields = {key: arguments[key] for key in _AS_GIVEN if key in arguments}
        # A model that means none may give an empty text.
        named = arguments.get("name") or name_from_id(str(arguments.get("id")))
        fields.update(name=named, zone=zone, starts=starts, told=[_line(arguments)])
        if arguments.get(_SKILL):
            fields[_SKILL] = arguments[_SKILL]
        if arguments.get(_PAGE):
            fields["keeps"] = arguments[_PAGE]
        if arguments.get(_UNTIL):
            fields[_UNTIL] = {"words": arguments[_UNTIL]}
        if "max_dollars" in arguments:
            most = micro_dollars(arguments["max_dollars"])
            if isinstance(most, str):
                return most
            fields["max_micro_dollars"] = most
        # Each script by its name alone.
        fields.update(
            {key: _name_of(arguments, key) for key in _SCRIPT_KEYS if key in arguments}
        )
        # An account is saved as its tools, which are what the job's runs go by.
        tools = {t for name in _accounts_of(arguments) for t in connected[name]}
        if tools:
            fields["connector_tools"] = list[JsonValue](sorted(tools))
        # A saved job with no channel replies on the phone, so this Mac is
        # written down.
        fields.setdefault("channel", "terminal")
        return fields

    async def apply(
        self, name: str, arguments: JsonObject, plan: Plan, confirmed: str | None = None
    ) -> ToolResult | Failure:
        """Save the job, or change nothing and say why."""
        del name, plan
        job_id = str(arguments.get("id"))
        self._applying.add(job_id)
        try:
            return await self._added(arguments)
        finally:
            self._applying.discard(job_id)

    async def check(self, probe: JsonObject) -> bool | None:
        """Say whether the probe's job is saved, or None for another probe.

        None too while the job's apply is in flight, as the port asks.
        """
        store = str(self._store)
        mine = probe.get("kind") == _PROBE_KIND and probe.get("store") == store
        if not mine or probe.get("id") in self._applying:
            return None
        saved = await self._saved.all()
        if isinstance(saved, Failure):
            return None
        return probe.get("id") in {each.job.id for each in saved}

    async def _added(self, arguments: JsonObject) -> ToolResult | Failure:
        # Looked at again: the ids used and the accounts may have changed
        # while the question was open.
        job = await self._job_of(arguments)
        if not isinstance(job, ScheduledJob):
            return job
        # The scripts go first: a kill before the job is saved leaves a
        # check no job names, which is harmless and listed.
        linked = self._linked(arguments)
        if linked is not None:
            return linked
        saved = await self._saved.put(
            JobPut(job, None, run_that_calls(arguments)), utc_text(self._clock.now())
        )
        if isinstance(saved, Failure):
            used = saved.kind == "conflict"
            return _refused(ID_USED.format(job.id)) if used else saved
        # Where its replies go is said here, since a model that wasn't told has
        # promised Telegram with no phone paired.
        where = "their phone" if job.channel == "telegram" else "this Mac"
        return ToolResult(
            f"Saved job {job.id}. Its replies go to {where}. The service runs it"
            " from its next tick, and the Jobs page shows its next time.",
            is_error=False,
            effect="done",
        )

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


def _line(arguments: JsonObject) -> JsonObject:
    # The brief as what the person told the job, with the message it came from
    # when the harness knows it.
    line = {"text": arguments.get("brief")}
    if "message" not in arguments:
        return line
    chat, message = arguments.get("from_chat"), arguments["message"]
    return {**line, "chat": chat, "message": message}


def _unwritten(message: str) -> Failure:
    # A write the drive refused may have happened in part.
    return Failure(
        kind="unavailable", effect="unknown", message=message, source=PROPOSE_JOB
    )


def _refused(text: str) -> ToolResult:
    return ToolResult(text, is_error=True, effect="none")


def _mail_words(
    job: ScheduledJob, connected: Mapping[str, Sequence[str]]
) -> str | None:
    # The arguments don't say that an empty list of senders lets anyone in.
    said = [
        MAIL_STARTS_IT.format(
            senders=", ".join(start.senders) or "anyone",
            account=name_of_account(start.account, connected),
        )
        for start in job.starts
        if isinstance(start, OnEmail)
    ]
    return " ".join(said) or None
