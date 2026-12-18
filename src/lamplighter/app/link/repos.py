"""The capability `repos`: you add, change and remove the repositories to code in.

The repositories are the `[[code.repos]]` entries of the settings file. A
change writes the file first, forced to the drive, and then puts the new
`[code]` settings where the service holds them, so the next coding session
takes it up with no restart. A kill between the two leaves the file, which
the next start reads.

A service that started with coding sessions off refuses a change, as
`bad_repo`: nothing would take it up until a restart.

What a handler expects to fail, and what each becomes:
- The settings file cannot be read, does not read as TOML, or its
  repositories cannot be found for sure: `bad_repo`, with the line that
  says why. You may have edited the file by hand while the service ran.
- The settings would not take the repository: `bad_repo`, with their line.
- The drive refuses to write the file: a fault, as any store's failure.
"""

import asyncio
import hashlib
import tomllib
from collections.abc import Awaitable, Callable, Mapping
from pathlib import Path
from typing import Any

from lamplighter.app.code_settings import REPO_DEFAULTS, CodeRepo
from lamplighter.app.link.act_runner import ActRow, Plan, Written
from lamplighter.app.link.context import LinkContext, MarkOf, ReadHandler
from lamplighter.app.link.wire_repos import RepoParts
from lamplighter.app.repo_entries import repo_entries, with_repo, without_repo
from lamplighter.app.repo_look import look_at
from lamplighter.app.settings_write import NotTaken, write_settings
from lamplighter.core.link import Difference, marked
from lamplighter.core.link.repo_lines import repo_lines
from lamplighter.ports import Failure, canonical_json
from lamplighter.ports.json_value import JsonValue
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import (
    CollectionName,
    Repo,
    RepoLookParams,
    RepoLookReturns,
    RepoRemoveParams,
    RepoRemoveReturns,
    RepoSaveParams,
    RepoSaveReturns,
    Rev,
)


def repo_record(repo: CodeRepo) -> Repo:
    """Give a repository of the settings as the link shows it."""
    return Repo(
        name=repo.name,
        path=repo.path,
        default_branch=repo.default_branch,
        remote=repo.remote,
        github=repo.github,
        test_command=repo.test_command,
        test_seconds=repo.test_seconds,
    )


def repos_mark(text: str) -> Rev:
    """Give the mark of the repositories: a hash of the file's `[code]` table.

    A file that does not read has a mark of its own words, so a fix of it
    moves the mark too.
    """
    try:
        kept: JsonValue = tomllib.loads(text).get("code")
    except tomllib.TOMLDecodeError as error:
        kept = str(error)
    return _hashed(kept)


async def repo_look(context: LinkContext, params: RepoLookParams) -> object:
    """Read the folder you chose, and say what a repository there would be."""
    parts = context.own.get(RepoParts)
    looked = await asyncio.to_thread(look_at, parts.git(), Path(params.path))
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    problem = None if looked.problem is None else marked(looked.problem, "harness")
    return RepoLookReturns(repo=looked.repo, problem=problem, at_pos=at_pos)


async def repo_save(
    context: LinkContext, params: RepoSaveParams, client: str
) -> Plan | Refusal | Failure:
    """Plan the save of one repository, checked against the file as it is now."""
    del client
    return save_plan(context.own.get(RepoParts), params)


def save_plan(parts: RepoParts, params: RepoSaveParams) -> Plan | Refusal | Failure:
    """Plan the save: the file's new text, its differences and what they say.

    The repository is named by `name`. One the file names already changes
    in place; any other is added.
    """
    if parts.held is None:
        return _bad_repo(CODING_OFF)
    text = parts.read()
    if isinstance(text, Failure):
        return _bad_repo(text.message)
    asked = params.repo
    entries = repo_entries(text)
    if isinstance(entries, Failure):
        return _bad_repo(entries.message)
    new_text = with_repo(text, asked)
    if isinstance(new_text, Failure):
        return _bad_repo(new_text.message)
    found = next((entry for entry in entries if entry.get("name") == asked.name), None)
    differences = _differences(asked, found)
    changed = new_text if differences else None
    return Plan(
        way=Written(_writer(parts, changed, RepoSaveReturns(at_pos=0))),
        state=repos_mark(text),
        shown=params.rev,
        differences=differences,
        statement=repo_lines(asked.name, differences),
    )


async def repo_remove(
    context: LinkContext, params: RepoRemoveParams, client: str
) -> Plan | Refusal | Failure:
    """Plan taking a repository out of the settings. Its copies stay.

    One the file does not name is already out: done, with nothing written,
    so a repeat after a kill ends the same.
    """
    del client
    return remove_plan(context.own.get(RepoParts), params)


def remove_plan(parts: RepoParts, params: RepoRemoveParams) -> Plan | Refusal | Failure:
    """Plan the removal: the file's new text, or none when it names no such one."""
    if parts.held is None:
        return _bad_repo(CODING_OFF)
    text = parts.read()
    if isinstance(text, Failure):
        return _bad_repo(text.message)
    new_text = without_repo(text, params.name)
    if isinstance(new_text, Failure):
        return _bad_repo(new_text.message)
    written = Written(_writer(parts, new_text, RepoRemoveReturns(at_pos=0)))
    return Plan(way=written, state=repos_mark(text))


def _writer(
    parts: RepoParts, new_text: str | None, answer: object
) -> Callable[[], Awaitable[object]]:
    # The write the act makes: the settings file, then the held `[code]`,
    # and then `answer`. With no new text nothing changes, and nothing is
    # written. The plan is made only with something held.
    held = parts.held
    assert held is not None

    async def write() -> object:
        if new_text is None:
            return answer
        place = write_settings(parts.settings_file, new_text)
        if isinstance(place, NotTaken):
            return _bad_repo(place.line)
        if isinstance(place, Failure):
            return place
        # Adding or removing an entry of `code.repos` leaves a `[code]`.
        assert place.code is not None
        held.put(place.code)
        return answer

    return write


def _differences(
    asked: Repo, found: Mapping[str, Any] | None
) -> tuple[Difference, ...]:
    # Each field of the repository that saving it changes. A repository the
    # file does not name is one difference, named `repo`, then each field it
    # is given, so a challenge says all of what is added.
    if found is None:
        added = (Difference(name, None, after) for name, after in _fields(asked))
        new = (Difference("repo", None, asked.name),)
        return new + tuple(each for each in added if each.after is not None)
    was = {**REPO_DEFAULTS, **found}
    return tuple(
        Difference(name, was.get(name), after)
        for name, after in _fields(asked)
        if not _same(name, was.get(name), after)
    )


def _fields(asked: Repo) -> tuple[tuple[str, JsonValue], ...]:
    # The fields a save sets, as the settings file writes them.
    return (
        ("path", asked.path),
        ("default_branch", asked.default_branch),
        ("remote", asked.remote),
        ("github", asked.github),
        ("test_command", list(asked.test_command)),
        ("test_seconds", asked.test_seconds),
    )


def _same(name: str, before: JsonValue, after: JsonValue) -> bool:
    # A folder is the same when it is the same place, however it is written.
    if name == "path" and isinstance(before, str) and isinstance(after, str):
        return Path(before).expanduser().resolve() == Path(after).expanduser().resolve()
    return before == after


# Why a change is refused by a service that started with no `[code]`.
CODING_OFF = (
    "Coding sessions are off in this service, as the settings had no [code]"
    " table when it started. Add one to the settings file, then restart the"
    " service."
)


def _bad_repo(line: str) -> Refusal:
    return refusal("bad_repo", line)


async def _repos_rev(context: LinkContext) -> Rev | Failure:
    # A file that cannot be read has a mark of its own words, as one that
    # does not read as TOML has, so a fix of it moves the mark.
    parts = context.own.find(RepoParts)
    if parts is None:
        return repos_mark("")
    text = parts.read()
    return _hashed(text.message) if isinstance(text, Failure) else repos_mark(text)


def _hashed(value: JsonValue) -> Rev:
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


READS: Mapping[str, ReadHandler] = {"repo.look": repo_look}

ACTS: Mapping[str, ActRow] = {
    "repo.save": ActRow(handler=repo_save),
    "repo.remove": ActRow(handler=repo_remove),
}

MARKS: Mapping[CollectionName, MarkOf] = {"repos": _repos_rev}
