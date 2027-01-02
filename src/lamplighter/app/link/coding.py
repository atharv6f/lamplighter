"""The capability `coding`: coding sessions and reviews, the working copies, the repos.

What a handler expects to fail, and what each becomes:
- The copies cannot be listed, or one copy's line cannot be read, as when
  git will not run: `not_ready`, with the workspace's own words.
- A copy's newest save cannot be read: the change's `problem`, since the
  copy itself was found.
- The blob of the whole change cannot be looked for: a fault, as any
  store's failure.
- GitHub cannot be asked for your repositories: the list's `problem`.
- A discard fails part way: `not_ready`, with the workspace's own words
  and how far it went as the refusal's effect.
"""

import hashlib
from collections.abc import Mapping, Sequence

from lamplighter.app.copy_info import info_of
from lamplighter.app.link.act_runner import ActRow
from lamplighter.app.link.code_starts import code_carry_on, code_review, code_start
from lamplighter.app.link.context import LinkContext, MarkOf, ReadHandler
from lamplighter.app.link.copy_discard import copy_discard
from lamplighter.app.link.link_coding import Copies, LinkCoding
from lamplighter.app.link.quiet_lanes import EveryTurn
from lamplighter.app.link.run_record_parts import RunRecordParts
from lamplighter.app.link.session_send import after_send
from lamplighter.app.link.session_shelf import SessionShelf
from lamplighter.core import DIFF_TYPE, NoCoding
from lamplighter.core.link import (
    changed_file_of,
    copies_mark,
    copies_newest_first,
    copy_of,
    marked,
    marked_up_to_limit,
    sessions_by_copy,
    unread_copies_mark,
)
from lamplighter.ports import (
    BlobHandle,
    Failure,
    Snapshot,
    WorkspaceInfo,
    is_id,
    joined_name,
)
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import TEXT_CHARS, Refusal, refusal

NO_COPY = "No copy has that id."
CODING_OFF = "No copy has that id: the settings turn coding sessions off."
NOT_READ = "The copies could not be read: {message}"
DISCARDED = "The copy was discarded, and its change with it."
UNFINISHED = "A stop cut the copy's making off, so it has no change."
NO_SAVE = "No save of the copy has run yet, so its change is not known."
SAVE_REFUSED = "The newest save of the copy did not go through: {problem}"
SAVE_UNREAD = "The newest save of the copy could not be read: {message}"


async def copy_list(
    context: LinkContext, params: records.CopyListParams
) -> records.CopyListReturns | Refusal | Failure:
    """Give every copy, newest first, each with who holds it and who worked in it."""
    del params
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    parts = context.own.get(LinkCoding)
    # Read before the copies: a run that starts meanwhile shows on the
    # stream, where its start event comes after this answer's place.
    holders = parts.holders()
    infos = await _infos(parts.copies())
    if isinstance(infos, Refusal):
        return infos
    worked = await _worked_in(context)
    if isinstance(worked, Failure):
        return worked
    held: Mapping[str, str] = {} if holders is None else holders
    copies = tuple(
        copy_of(info, held.get(info.workspace_id), worked.get(info.workspace_id, ()))
        for info in copies_newest_first(infos)
    )
    return records.CopyListReturns(
        copies=copies,
        holders_known=holders is not None,
        rev=copies_mark(infos),
        at_pos=at_pos,
    )


async def repo_list(
    context: LinkContext, params: records.RepoListParams
) -> records.RepoListReturns | Failure:
    """Give the repositories of your GitHub account, as GitHub gives them now.

    A list that could not be read says why, and an account that is not
    connected is no problem: it is a thing to do.
    """
    del params
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    host = context.own.get(LinkCoding).host()
    if isinstance(host, NoCoding):
        return _no_repos(False, host.reason, at_pos)
    repos = await host.repos()
    if isinstance(repos, Failure):
        if repos.kind == "needs_user":
            return _no_repos(False, None, at_pos)
        return _no_repos(True, repos.message, at_pos)
    listed = tuple(
        records.Repo(
            name=repo.name, default_branch=repo.default_branch, private=repo.private
        )
        for repo in repos
    )
    return records.RepoListReturns(connected=True, repos=listed, at_pos=at_pos)


def _no_repos(
    connected: bool, problem: str | None, at_pos: int
) -> records.RepoListReturns:
    said = None if problem is None else marked(problem, "harness")
    return records.RepoListReturns(
        connected=connected, repos=(), problem=said, at_pos=at_pos
    )


async def copy_changes(
    context: LinkContext, params: records.CopyChangesParams
) -> records.CopyChangesReturns | Refusal | Failure:
    """Give a copy's newest save against its base: each changed path, and the diff."""
    if not is_id(params.workspace):
        return refusal("no_such", NO_COPY)
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    parts = context.own.get(LinkCoding)
    copies = parts.copies()
    if copies is None:
        return refusal("no_such", CODING_OFF)
    info = await info_of(copies.workspace, params.workspace)
    if isinstance(info, Failure):
        return refusal("not_ready", NOT_READ.format(message=info.message))
    if info is None:
        return refusal("no_such", NO_COPY)
    worked = await _worked_in(context)
    if isinstance(worked, Failure):
        return worked
    holders = parts.holders() or {}
    copy = copy_of(
        info, holders.get(info.workspace_id), worked.get(info.workspace_id, ())
    )
    newest = await _newest(copies, info)
    if isinstance(newest, records.MarkedText):
        return _not_read(copy, newest, at_pos)
    return await _read(context, copies, copy, newest, at_pos)


async def _infos(copies: Copies | None) -> Sequence[WorkspaceInfo] | Refusal:
    if copies is None:
        return ()
    infos = await copies.workspace.workspaces()
    if isinstance(infos, Failure):
        return refusal("not_ready", NOT_READ.format(message=infos.message))
    return infos


async def _worked_in(context: LinkContext) -> Mapping[str, Sequence[str]] | Failure:
    # Each session's record names its copy, so the sessions that worked in
    # a copy are found from the shelf the list of sessions keeps.
    feed = context.feed.parts
    infos = await context.log.sessions(None)
    if isinstance(infos, Failure):
        return infos
    folds = await context.own.get(SessionShelf).folds(feed.log, feed.outside, infos)
    if isinstance(folds, Failure):
        return folds
    return sessions_by_copy(fold.session for fold in folds if fold.session is not None)


async def _newest(copies: Copies, info: WorkspaceInfo) -> Snapshot | records.MarkedText:
    # The copy's newest save, or why its change cannot be read. Words
    # that quote the copy are its writer's, as the diff is.
    if info.state == "discarded":
        return marked(DISCARDED, "harness")
    if info.state == "unfinished":
        return marked(UNFINISHED, "harness")
    newest = await copies.workspace.newest(info.workspace_id)
    writer = _writer(info.tainted)
    if isinstance(newest, Failure):
        return marked(SAVE_UNREAD.format(message=newest.message), writer)
    if newest is None:
        return marked(NO_SAVE, "harness")
    if newest.problem is not None:
        return marked(SAVE_REFUSED.format(problem=newest.problem), writer)
    return newest


def _not_read(
    copy: records.Copy, problem: records.MarkedText, at_pos: int
) -> records.CopyChangesReturns:
    return records.CopyChangesReturns(
        copy=copy,
        files=(),
        added=0,
        removed=0,
        text=marked("", "harness"),
        problem=problem,
        at_pos=at_pos,
    )


async def _read(
    context: LinkContext,
    copies: Copies,
    copy: records.Copy,
    newest: Snapshot,
    at_pos: int,
) -> records.CopyChangesReturns | Failure:
    runner_files = copies.runner_files(joined_name(copy.repos))
    text = await _diff_text(context, newest, _writer(copy.read_outside))
    if isinstance(text, Failure):
        return text
    return records.CopyChangesReturns(
        copy=copy,
        commit=newest.commit,
        files=tuple(changed_file_of(file, runner_files) for file in newest.files),
        added=newest.added,
        removed=newest.removed,
        text=text,
        at_pos=at_pos,
    )


async def _diff_text(
    context: LinkContext, newest: Snapshot, writer: records.TextSource
) -> records.MarkedText | Failure:
    # A diff longer than a text sent whole is cut, and its whole named by
    # the blob each save keeps of its diff, which `record.blob` reads in
    # pieces. The read keeps that blob longer and saves none: a diff whose
    # blob is gone, or was too large to keep, is sent cut with no whole.
    # A diff the save itself cut is far longer than a text sent whole, so
    # it is cut here too.
    whole = None
    if len(newest.diff_text) > TEXT_CHARS:
        data = newest.diff_text.encode("utf-8")
        kept = BlobHandle(hashlib.sha256(data).hexdigest(), len(data), DIFF_TYPE)
        held = await context.own.get(RunRecordParts).blobs.renew(kept)
        if isinstance(held, Failure):
            return held
        if held:
            whole = records.BlobRef(id=kept.sha256, bytes=kept.size)
    return marked_up_to_limit(newest.diff_text, writer, whole)


def _writer(read_outside: bool) -> records.TextSource:
    # The copy's files are the model's work, and outside text's once a
    # session that read some wrote in the copy.
    return "outside" if read_outside else "model"


async def _copies_rev(context: LinkContext) -> records.Rev | Failure:
    # A link with no coding wired, as some tests', has no copies.
    parts = context.own.find(LinkCoding)
    infos = await _infos(None if parts is None else parts.copies())
    if isinstance(infos, Refusal):
        # Copies that cannot be read have a mark of the words that say why,
        # so the mark moves once they can be read again.
        return unread_copies_mark(infos.message.text)
    return copies_mark(infos)


# Each start saves its session's first row, which the coding lane looks
# for once woken, as `session.start`'s is.
ACTS: Mapping[str, ActRow] = {
    "code.start": ActRow(handler=code_start, after_save=after_send),
    "code.review": ActRow(handler=code_review, after_save=after_send),
    "code.carry_on": ActRow(handler=code_carry_on, after_save=after_send),
    # Every lane is held, so no turn works in the copy as it goes.
    "copy.discard": ActRow(handler=copy_discard, waits_for=EveryTurn()),
}

READS: Mapping[str, ReadHandler] = {
    "copy.list": copy_list,
    "copy.changes": copy_changes,
    "repo.list": repo_list,
}

MARKS: Mapping[records.CollectionName, MarkOf] = {"copies": _copies_rev}
