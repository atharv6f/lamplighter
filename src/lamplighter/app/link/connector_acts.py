"""The acts on a connector's tools: approve, answer for a tool, sign out.

Each act changes what the next run is given, so after its write the
service builds its connectors again; a run under way keeps its tools.

`connector.check` is listed here too; it has its own file, since it calls
the server before the lock and changes nothing a run is given. The acts on
which accounts there are have theirs, `account_acts.py`.

What a handler expects to fail, and what each becomes:
- No account you have, or no row of its file the tool's, is the one named:
  `no_such`.
- The tools differ from the ones `connector.get` last showed, or the
  service holds no read of them, as after a restart: `changed_since_shown`.
- Your file does not read, does not fit the tools shown, your answers do not
  read, or one would allow a tool that always asks: `bad_request`.
- Another account of the app has the name: `name_taken`.
- The Keychain refuses a sign-out: `bad_request`, with its words.
"""

from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import replace

from lamplighter.app.account_rows import write_rows
from lamplighter.app.connector_approval import approved
from lamplighter.app.connector_changed import LiveRead
from lamplighter.app.connector_file import FileLimits, MappingFile
from lamplighter.app.connector_save import rows_new_since, save_approval
from lamplighter.app.connector_switches import Answers, write_answers
from lamplighter.app.link.account_acts import Rows, rows_read, with_name
from lamplighter.app.link.account_files import ServerFiles
from lamplighter.app.link.act_runner import ActRow, Plan, Prepared, Saved, Written
from lamplighter.app.link.app_asks import (
    JOB_CHANGED,
    account_given,
    chats_carried_on,
    wake_the_work,
)
from lamplighter.app.link.connector_check import connector_check
from lamplighter.app.link.connector_shown import may_allow, tools_hash
from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.jobs_parts import JobsParts
from lamplighter.app.link.saved_job import saved_job
from lamplighter.app.link.wire_connectors import ConnectorParts
from lamplighter.core import Account, escaped
from lamplighter.core.link import Difference, marked
from lamplighter.ports import ActChange, Failure, JsonObject, SavedJob, utc_text
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import (
    AccountAnswer,
    ConnectorApproveParams,
    ConnectorApproveReturns,
    ConnectorSetAnswersParams,
    ConnectorSetAnswersReturns,
    ConnectorSignOutParams,
    ConnectorSignOutReturns,
    ConnectorTool,
    MarkedText,
    ToolAnswer,
)

_CHANGED = "The connector's tools changed since you were shown them. Read it again."
# From what gives a run nothing to what gives it most.
_MORE: tuple[AccountAnswer, ...] = ("never", "ask", "allow")
# What is said of an answer that a rule in the settings holds back for now.
_ONCE_LET: Mapping[AccountAnswer, str] = {
    "allow": "Without asking you, once no rule in Settings is stricter",
    "ask": "Asking you first, once no rule in Settings forbids it",
}


async def connector_approve(
    context: LinkContext, params: ConnectorApproveParams, client: str
) -> Plan | Refusal | Failure:
    """Plan writing the approved copy from the tools `connector.get` showed.

    The server is never called here: the copy holds the definitions the
    service kept for the hash you were shown. A row new since the copy you
    approved before is saved as never used, unless `answers` says otherwise.
    The account keeps the name it was shown with, or gets the one you gave.
    A chat that asked for the app carries on, and so does the job you name.
    """
    parts = context.own.get(ConnectorParts)
    files = parts.files_of(params.server)
    if isinstance(files, Refusal):
        return files
    read = parts.live.get(files.server)
    if read is None or tools_hash(files, read.definitions) != params.tools_hash:
        return refusal("changed_since_shown", _CHANGED)
    answered = _to_approve(files, read, params.answers or (), parts.sources.limits)
    if isinstance(answered, Refusal):
        return answered
    answers = answered[1]
    rows = _with_its_name(parts, files, params.name)
    if isinstance(rows, Refusal):
        return rows
    shown = await _before_and_after(parts, files, answered, read.definitions)
    if isinstance(shown, Failure):
        return shown
    was, tools = shown
    if params.job is not None:
        job = await saved_job(context.own.get(JobsParts), params.job)
        if not isinstance(job, SavedJob):
            return job

    async def write() -> object:
        assert files.text is not None, "a usable file has bytes"
        # Before the copy, as a kill between the two must not leave a tool in
        # use that you said never to use.
        write_answers(parts.store_dir, files.server, answers)
        write_rows(parts.store_dir, rows)
        unsaved = save_approval(
            parts.store_dir,
            files.server,
            files.text,
            read.revision,
            read.definitions,
            utc_text(context.clock.now()),
            new_rows=frozenset(),
        )
        if unsaved is not None:
            return refusal("bad_request", escaped(unsaved))
        await parts.changed()
        return await _work_carried_on(context, params, client)

    return Plan(
        way=Written(write),
        state=params.tools_hash,
        statement=(
            *(
                _first_lines(files, tools, answers)
                if files.copy is None
                else _approve_lines(files, was, tools, answered)
            ),
            *_for_the_job(params.job),
        ),
        why="adds_power",
    )


def _with_its_name(
    parts: ConnectorParts, files: ServerFiles, name: str | None
) -> Rows | Refusal:
    # The rows of your accounts with this one's name in, new or as it was shown.
    rows = rows_read(parts)
    if isinstance(rows, Refusal):
        return rows
    kept = files.account.name if name is None else name
    return with_name(rows, parts, files.server, kept)


async def _work_carried_on(
    context: LinkContext, params: ConnectorApproveParams, client: str
) -> Saved | Refusal | Failure:
    # What the approval saves beside the account: the message that carries each
    # chat on that asked for the app, and the job that gets the account.
    rows = await chats_carried_on(context)
    if isinstance(rows, Failure):
        return rows
    given = ActChange()
    if params.job is not None:
        change = await account_given(context, params.job, params.server, client)
        if not isinstance(change, ActChange):
            return change
        given = change
    return Saved(
        replace(given, accept=rows),
        ConnectorApproveReturns(at_pos=0),
        clash=refusal("changed_since_shown", JOB_CHANGED),
    )


async def connector_set_answers(
    context: LinkContext, params: ConnectorSetAnswersParams, client: str
) -> Plan | Refusal | Failure:
    """Plan saving what a run may do with some tools of an account.

    Less than before takes power away and is done at once. More is strong,
    and its challenge names each tool that gets more.
    """
    del client
    parts = context.own.get(ConnectorParts)
    files = parts.files_of(params.server)
    if isinstance(files, Refusal):
        return files
    usable = _usable(files)
    if isinstance(usable, Refusal):
        return usable
    mapping, said = usable
    answers = _with_answers(files, mapping, said, params.answers)
    if isinstance(answers, Refusal):
        return answers
    shown = await _before_and_after(parts, files, (said, answers), None)
    if isinstance(shown, Failure):
        return shown
    was, now = shown
    # An answer that a rule in the settings holds back gives no more today, but it
    # does once that rule goes. So what is saved counts as well as what is shown.
    saved: list[tuple[AccountAnswer, AccountAnswer]] = [
        (said.get(tool.name, tool.answer), answers.get(tool.name, tool.answer))
        for tool in was
    ]

    async def write() -> object:
        write_answers(parts.store_dir, files.server, answers)
        await parts.changed()
        return ConnectorSetAnswersReturns(at_pos=0)

    more = [
        tool
        for before, tool, (old, new) in zip(was, now, saved, strict=True)
        if _is_more(before.answer, tool.answer) or _is_more(old, new)
    ]
    lines = [
        f"Let your chats and jobs do more in {files.account.called}?",
        *given_lines(files.server, more, answers),
    ]
    return Plan(
        way=Written(write),
        state=tools_hash(files, parts.definitions(files)),
        differences=tuple(
            Difference("answer", before.answer, after.answer)
            for before, after in zip(was, now, strict=True)
            if before.answer != after.answer
        )
        + tuple(Difference("answer", old, new) for old, new in saved if old != new),
        statement=tuple(marked(line, "harness") for line in lines),
    )


async def connector_sign_out(
    context: LinkContext, params: ConnectorSignOutParams, client: str
) -> Plan | Refusal | Failure:
    """Plan removing the server's sign-in from the Keychain.

    A server whose file does not read is signed out too, as the command
    does. One with no sign-in kept is signed out already, so a repeat
    after a kill ends the same.
    """
    del client
    parts = context.own.get(ConnectorParts)
    files = parts.files_of(params.server)
    if isinstance(files, Refusal):
        return files
    return Plan(
        way=Written(_signed_out(parts, files)),
        state=tools_hash(files, parts.definitions(files)),
    )


def _to_approve(
    files: ServerFiles,
    read: LiveRead,
    given: Sequence[ToolAnswer],
    limits: FileLimits,
) -> tuple[Answers, Answers] | Refusal:
    # The answers as they would be had you given none now, and as you gave them.
    usable = _usable(files)
    if isinstance(usable, Refusal):
        return usable
    mapping, said = usable
    before = dict(said)
    for tool in rows_new_since(files.copy, mapping, limits):
        before[tool] = "never"
    answers = _with_answers(files, mapping, before, given)
    if isinstance(answers, Refusal):
        return answers
    fits = approved(mapping, read.definitions)
    return refusal("bad_request", fits) if isinstance(fits, str) else (before, answers)


async def _before_and_after(
    parts: ConnectorParts,
    files: ServerFiles,
    answers: tuple[Answers, Answers],
    live: Mapping[str, JsonObject] | None,
) -> tuple[tuple[ConnectorTool, ...], tuple[ConnectorTool, ...]] | Failure:
    before = await parts.tools(replace(files, answers=answers[0]), live)
    if isinstance(before, Failure):
        return before
    after = await parts.tools(replace(files, answers=answers[1]), live)
    return after if isinstance(after, Failure) else (before, after)


def _usable(files: ServerFiles) -> tuple[MappingFile, Answers] | Refusal:
    # The file and your answers. An act on a file that does not read, or
    # whose answers do not, would write what you were not shown.
    if not isinstance(files.mapping, MappingFile):
        return refusal("bad_request", escaped(files.mapping))
    if isinstance(files.answers, str):
        return refusal("bad_request", escaped(files.answers))
    return files.mapping, files.answers


def _with_answers(
    files: ServerFiles,
    mapping: MappingFile,
    before: Answers,
    given: Sequence[ToolAnswer],
) -> Answers | Refusal:
    # What was said before with what is said now, or the refusal of an answer
    # that no tool or not this one can have.
    rows = {row.model_name: row for row in mapping.rows}
    for each in given:
        row = rows.get(each.tool)
        if row is None:
            return refusal(
                "no_such", f"{files.server} has no tool named {escaped(each.tool)}."
            )
        if each.answer == "allow" and not may_allow(row, files.account):
            return refusal("bad_request", f"{each.tool} always asks first.")
    return {**before, **{each.tool: each.answer for each in given}}


def _signed_out(
    parts: ConnectorParts, files: ServerFiles
) -> Callable[[], Awaitable[object]]:
    async def write() -> object:
        refused = await parts.sign_out(files)
        if refused is not None:
            return refused
        await parts.changed()
        return ConnectorSignOutReturns(at_pos=0)

    return write


def _for_the_job(job: str | None) -> tuple[MarkedText, ...]:
    if job is None:
        return ()
    line = f"The job {job} gets all that isn't Never, and runs now."
    return (marked(line, "harness"),)


def _first_lines(
    files: ServerFiles, tools: Sequence[ConnectorTool], answers: Answers
) -> tuple[MarkedText, ...]:
    # Every tool is new, so they are named by what a run does with them, and
    # not in a line or two each, which nobody reads to the end.
    lines = [
        f"Let your chats use {whose(files.account)}?",
        "A job can only use the tools its brief names.",
        *given_lines(files.server, tools, answers),
    ]
    return tuple(marked(line, "harness") for line in lines)


def _approve_lines(
    files: ServerFiles,
    was: Sequence[ConnectorTool],
    tools: Sequence[ConnectorTool],
    answered: tuple[Answers, Answers],
) -> tuple[MarkedText, ...]:
    # `was` is each tool as it would be had you given no answer now.
    news = [tool for tool in tools if tool.change != "same"]
    more = [
        tool
        for before, tool in zip(was, tools, strict=True)
        if tool.change == "same"
        and (
            _is_more(before.answer, tool.answer)
            or _is_more(
                answered[0].get(tool.name, before.answer),
                answered[1].get(tool.name, before.answer),
            )
        )
    ]
    lines = [f"Let your chats use {whose(files.account)} with these changes?"]
    for label, named in (
        ("New", [tool for tool in news if tool.change == "new"]),
        ("Changed", [tool for tool in news if tool.change != "new"]),
        ("Allowed more", more),
    ):
        if named:
            lines.append(f"{label}: {_named(files.server, named)}.")
    lines += given_lines(files.server, (*news, *more), answered[1])
    return tuple(marked(line, "harness") for line in lines)


def _is_more(before: AccountAnswer, after: AccountAnswer) -> bool:
    return _MORE.index(after) > _MORE.index(before)


def given_lines(
    server: str, tools: Sequence[ConnectorTool], answers: Answers
) -> list[str]:
    """Say what a run may do with the tools: by itself, after asking, or not at all.

    `answers` are those to be saved. One that gives more than your settings let a
    run do is said too, since it counts once they let it.
    """
    by_itself = [tool for tool in tools if tool.answer == "allow"]
    asking = [tool for tool in tools if tool.answer == "ask"]
    never = [tool for tool in tools if tool.answer == "never"]
    lines: list[str] = []
    if by_itself:
        lines.append(f"Without asking you: {_named(server, by_itself)}.")
    if asking:
        lines.append(
            "Asking you first:"
            f" {', '.join(_with_who_sees(server, tool) for tool in asking)}."
        )
    if never:
        lines.append(f"Never used: {_named(server, never)}.")
    held = [
        tool
        for tool in tools
        if _is_more(tool.answer, answers.get(tool.name, tool.answer))
    ]
    for answer, label in _ONCE_LET.items():
        named = [tool for tool in held if answers.get(tool.name) == answer]
        if named:
            lines.append(f"{label}: {_named(server, named)}.")
    return lines


def whose(account: Account) -> str:
    """Give an account's app, with whose it is when that is known."""
    # The address says which of two accounts it is before either has a name.
    if account.address is None:
        return account.title
    return f"{account.title} ({escaped(account.address)})"


def _named(server: str, tools: Sequence[ConnectorTool]) -> str:
    return ", ".join(_plain_name(server, tool) for tool in tools)


def _plain_name(server: str, tool: ConnectorTool) -> str:
    return tool.name.removeprefix(f"{server}__").replace("_", " ")


def _with_who_sees(server: str, tool: ConnectorTool) -> str:
    seen = " (others can see it)" if tool.seen_by_others else ""
    return _plain_name(server, tool) + seen


ACTS: Mapping[str, ActRow] = {
    "connector.approve": ActRow(handler=connector_approve, after_save=wake_the_work),
    "connector.set_answers": ActRow(handler=connector_set_answers),
    "connector.sign_out": ActRow(handler=connector_sign_out),
    "connector.check": ActRow(handler=Prepared(connector_check)),
}
