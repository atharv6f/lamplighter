"""Carries out one call of an artifact tool: make, read, change, find or fill.

A kill can come between a save and its result. The call then runs once more,
and must ask the store for exactly the save it asked for before, which the
store answers with what it did then. So every id is worked out from the call,
and a change is worked out on the version the first run saw, which is saved
with the call's intent.
"""

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime, tzinfo
from functools import partial
from typing import cast

from lamplighter.core import artifact_replies as replies
from lamplighter.core.artifact_changes import (
    Edited,
    Refused,
    Since,
    edits_that_fit,
    part_ids,
    since,
)
from lamplighter.core.artifact_edits import edited_parts, with_edits
from lamplighter.core.artifact_history import history
from lamplighter.core.artifact_known import ArtifactReader, may_know_artifact
from lamplighter.core.artifact_looks import (
    PLAIN,
    look_changed,
    look_faults,
    look_with,
    new_look_faults,
)
from lamplighter.core.artifact_opening import head_for, named, refusal_of
from lamplighter.core.artifact_parts import ArtifactParts
from lamplighter.core.artifact_tabs import in_tabs, types_in
from lamplighter.core.artifact_tools import (
    CHANGE_ARTIFACT,
    FIND_ARTIFACTS,
    MAKE_ARTIFACT,
)
from lamplighter.core.core_call import CoreCall, CoreDone, run_in_core
from lamplighter.core.disagreement import DISAGREES, Disagreement, disagreements_in
from lamplighter.core.event_types import TOOL_RESULT
from lamplighter.core.file_into_document import FileText, file_into_document
from lamplighter.core.file_into_sheet import file_into_sheet, file_title
from lamplighter.core.fill_sheet import FILL_SHEET, FillCall, SheetFill, sheet_fill
from lamplighter.core.given_numbers import not_given
from lamplighter.core.going_back import go_back
from lamplighter.core.job_writing import JobWriting, job_writing
from lamplighter.core.left_as_yours import (
    KeptYours,
    changes_only_rows,
    left_as_yours,
    saved_kept,
)
from lamplighter.core.live_path import live_path
from lamplighter.core.page_rows import SHEET_SETTING
from lamplighter.core.run_deps import Deps
from lamplighter.core.run_events import open_run_id
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.run_view import CallRecord, OpenCall, RunView
from lamplighter.core.sheet_from_file import SheetText
from lamplighter.core.tabbed_form import TabbedForm
from lamplighter.core.tool_step import tool_payload
from lamplighter.core.your_words import tainted_at
from lamplighter.ports import (
    ArtifactAt,
    ArtifactChange,
    ArtifactEdit,
    ArtifactForm,
    ArtifactHead,
    ArtifactType,
    AttachedFile,
    BlobStore,
    ByRun,
    EventLog,
    Failure,
    GoBack,
    GoBackLayout,
    JsonObject,
    JsonValue,
    Look,
    NewArtifact,
    SavedLookUp,
    SavedVersion,
    ScheduledJob,
    SetLook,
    SetTitle,
    ToolEntry,
    ToolResult,
    Unreadable,
    artifact_id_for,
    artifact_part_id_for,
    effect_key,
    run_asker,
    to_plain,
)

# The most a search or a list gives.
_MOST_FOUND = 20
# From this many characters on, new text is worth the time of a second reading.
_MUCH = 600
_WRITES = (MAKE_ARTIFACT, CHANGE_ARTIFACT)
# Those worked out on the version there is as they start.
_CHANGES = (CHANGE_ARTIFACT, FILL_SHEET)
_VERSION, _TITLE = "artifact_version", "artifact_title"
_ROWS_ONLY = "artifact_rows_only"


@dataclass(frozen=True, slots=True)
class _Call:
    """What the work of one call reads, worked out once.

    `outside` says the session had read text from outside before the call, so
    what the call saves may hold some. `job` is the job whose own run this is,
    and `jobs` are all that there are.
    """

    key: str
    name: str
    reply_seq: int
    by: ByRun
    arguments: JsonObject
    kept_here: bool
    outside: bool
    session_id: str
    view: RunView
    artifacts: ArtifactParts
    log: EventLog
    blobs: BlobStore
    zone: tzinfo
    job: JobWriting | None
    jobs: tuple[ScheduledJob, ...]

    def said(self, name: str) -> str | None:
        """Give one of the call's texts, or None when it was left out."""
        value = self.arguments.get(name)
        return value if isinstance(value, str) else None

    def look(self) -> JsonObject:
        """Give what the call asks of the look, which is empty for nothing."""
        asked = self.arguments.get("look")
        return asked if isinstance(asked, dict) else {}

    def part_id(self, count: int) -> str:
        """Give the id of the call's new part number `count`."""
        return artifact_part_id_for(self.key, count)


@dataclass(frozen=True, slots=True)
class _Did:
    """What a call gave, and the version it saved when it saved one.

    `disagrees` is what it found that isn't what you wrote, for the run to ask about.
    """

    result: ToolResult | Failure
    saved: JsonObject | None = None
    disagrees: tuple[Disagreement, ...] = ()


async def run_artifact_call(
    session_id: str,
    view: RunView,
    call: OpenCall,
    entry: ToolEntry,
    spec: RunSpec,
    deps: Deps,
    decision: JsonObject,
) -> Failure | None:
    """Save `tool_intent`, do the tool's work, and save its result.

    A result of a call that saved something has a field `artifact` with the
    `id`, the `version`, the `type` and whether it was `made` or `changed`, so
    a client can show it without reading the text.
    """
    arguments, artifacts = call.call.arguments, deps.artifacts
    if arguments is None or artifacts is None:
        raise ValueError("an artifact call needs the stores and parsed arguments")
    jobs = await _jobs(deps)
    if isinstance(jobs, Failure):
        return jobs
    job = await job_writing(session_id, view.trigger, spec, deps, jobs)
    if isinstance(job, Failure):
        return job
    work = _Call(
        key=effect_key(session_id, call.reply_seq, call.place, 0),
        name=call.call.name,
        reply_seq=call.reply_seq,
        by=ByRun(session_id, open_run_id(view)),
        arguments=arguments,
        kept_here=spec.kept_here or view.kept_here,
        outside=tainted_at(view.tainted_from, call.reply_seq),
        session_id=session_id,
        view=view,
        artifacts=artifacts,
        log=deps.log,
        blobs=deps.blobs,
        zone=deps.zone() or UTC,
        job=job,
        jobs=jobs,
    )
    kept = await _kept(call, work)
    if isinstance(kept, Failure):
        return kept

    async def done() -> CoreDone:
        did = await _work(work, kept)
        payload = await tool_payload(view, call, entry, did.result, deps)
        if did.saved is not None:
            payload = {**payload, "artifact": did.saved}
        if did.disagrees:
            payload = {**payload, DISAGREES: to_plain(did.disagrees)}
        return CoreDone(payload)

    asked = CoreCall(session_id, call, entry, decision, kept)
    return await run_in_core(asked, view, deps, done)


async def _jobs(deps: Deps) -> tuple[ScheduledJob, ...] | Failure:
    if deps.saved_jobs is None:
        return ()
    every = await deps.saved_jobs.all()
    if isinstance(every, Failure):
        return every
    return tuple(each.job for each in every)


async def _kept(call: OpenCall, work: _Call) -> JsonObject | Failure:
    """Give what a change is worked out on: the version and the title now.

    With them goes whether the call may change nothing but rows. A call
    that ran before a kill has them in its intent.
    """
    if call.call.name not in _CHANGES:
        return {}
    if call.intents:
        first = call.intents[0].payload
        names = (_VERSION, _TITLE, _ROWS_ONLY)
        return {name: first[name] for name in names if name in first}
    head = await _head(work)
    if isinstance(head, Failure):
        return head
    if not isinstance(head, ArtifactHead):
        return {}
    rows_only = await _rows_only(work, head)
    if isinstance(rows_only, Failure):
        return rows_only
    return {_VERSION: head.version, _TITLE: head.title, _ROWS_ONLY: rows_only}


async def _rows_only(work: _Call, head: ArtifactHead) -> bool | Failure:
    """Say whether a job's run may change only the rows of the artifact.

    So it is with what the job keeps up to date. The run that made it is still
    putting right what it made, so it may change all of it.
    """
    kept = None if work.job is None else work.job.kept
    if kept is None or not kept.holds(head.artifact_id):
        return False
    versions = await work.artifacts.library.versions(head.artifact_id)
    if isinstance(versions, Failure):
        return versions
    made_by = min(versions, key=lambda each: each.version).by
    return not (isinstance(made_by, ByRun) and made_by.session_id == work.by.session_id)


async def _work(work: _Call, kept: JsonObject) -> _Did:
    name = work.name
    if name == MAKE_ARTIFACT:
        return await _make(work)
    if name == CHANGE_ARTIFACT and "back_to" in work.arguments:
        return await _go_back(work, kept)
    if name in _CHANGES:
        return await _change(work, kept)
    if name == FIND_ARTIFACTS:
        return _Did(await _find(work))
    return _Did(await _read(work))


def _told(text: str, outside: bool = False) -> ToolResult:
    return ToolResult(text, is_error=False, effect="none", clean=not outside)


def _not_there(text: str) -> ToolResult:
    # Not a refusal: what the next read asks for may be there.
    return ToolResult(text, is_error=True, effect="none", clean=True)


async def _head(work: _Call) -> ArtifactHead | ToolResult | Failure:
    """Give what the call's artifact is, or the answer for one it can't have."""
    artifact_id = work.said("id") or ""
    if _is_the_jobs(work, artifact_id):
        # Your yes to the job was for what it keeps up to date too.
        head = await work.artifacts.library.head(artifact_id)
        if head is not None and (isinstance(head, Failure) or head.deleted_at is None):
            return head
    return await head_for(work.artifacts, artifact_id, _reader(work), work.log)


def _reader(work: _Call) -> ArtifactReader:
    return ArtifactReader(work.session_id, work.kept_here, work.view.sent_out)


def _is_the_jobs(work: _Call, artifact_id: str) -> bool:
    """Say whether the run's job keeps this up to date."""
    kept = None if work.job is None else work.job.kept
    return kept is not None and kept.holds(artifact_id)


async def _may_read(work: _Call, head: ArtifactHead) -> bool | Failure:
    if _is_the_jobs(work, head.artifact_id):
        return True
    return await may_know_artifact(work.artifacts, head, _reader(work), work.log)


async def _opened(
    work: _Call,
) -> tuple[ArtifactHead, ArtifactForm] | ToolResult | Failure:
    """Give the call's artifact with its form, or why it can't be opened."""
    head = await _head(work)
    if not isinstance(head, ArtifactHead):
        return head
    if head.type not in work.artifacts.forms:
        return refusal_of(replies.NO_FORM.format(type=head.type))
    return head, TabbedForm(work.artifacts.forms, head.type)


# --- make


async def _make(work: _Call) -> _Did:
    form = next(
        each
        for name, each in work.artifacts.forms.items()
        if name == work.arguments["type"]
    )
    if "file" in work.arguments:
        return await _make_from_file(work, form)
    before = await _made_before(work)
    if isinstance(before, Failure):
        return _Did(before)
    title, text = work.said("title"), work.said("text")
    if text is None:
        how = replies.HOW.format(how=form.how_to)
        return _Did(_told(f"{how}\n\n{replies.make_or_change(before)}"))
    if before and not _was_told_of_others(work):
        # Measured with a model on this Mac: asked to turn a board, it wrote a second
        # one at once, so what the tool says of itself is not enough. A second one
        # that is wanted costs one more round.
        return _not_made(replies.make_or_change(before))
    if title is None:
        return _not_made("Give it a title.")
    did = await _make_of(work, form, title, text)
    if replies.was_told(_saving(work.view), form.how_to):
        return did
    return _for_untold(did, form)


async def _made_before(work: _Call) -> list[ArtifactHead] | Failure:
    """Give what the chat made or changed before this run, the newest first.

    What this run made is left out: a message can ask for two things.
    """
    events = await work.log.read(work.session_id, 0)
    if isinstance(events, Failure):
        return events
    ids = [
        str(saved["id"])
        for event in reversed(live_path(events))
        if event.type == TOOL_RESULT and event.run_id != work.by.run_id
        if isinstance(saved := event.payload.get("artifact"), dict)
    ]
    before = list[ArtifactHead]()
    for artifact_id in dict.fromkeys(ids):
        head = await work.artifacts.library.head(artifact_id)
        if isinstance(head, Failure):
            return head
        if head is None or head.deleted_at is not None:
            continue
        known = await _may_read(work, head)
        if isinstance(known, Failure):
            return known
        if known:
            before.append(head)
        if len(before) == _MOST_FOUND:
            break
    return before


def _was_told_of_others(work: _Call) -> bool:
    """Say whether the model had read what the chat has before it wrote this call.

    A call of the same reply was written at the same time, so its answer was not
    read yet. Only this tool's answers count: that of a change can repeat a text.
    """
    return replies.names_others(
        [
            call
            for call in work.view.calls
            if call.key[0] == MAKE_ARTIFACT and call.reply_seq < work.reply_seq
        ]
    )


def _for_untold(did: _Did, form: ArtifactForm) -> _Did:
    """Add to the answer for a model that wrote before it asked how.

    What it wrote is kept if it can be read: writing it all again takes a model
    on this Mac more than a minute. If it can't be read, the rules come with why.
    """
    result = did.result
    if isinstance(result, Failure) or form.how_to in result.text:
        return did
    # It can't stay as it is, and the faults say how to put it right.
    if replies.names_faults(result.text):
        return did
    more = replies.WRITTEN_UNTOLD
    if result.is_error:
        more = f"{replies.READ_HOW_FIRST}\n\n{form.how_to}"
    return replace(did, result=replace(result, text=f"{result.text}\n\n{more}"))


async def _make_from_file(work: _Call, form: ArtifactForm) -> _Did:
    """Make an artifact of a copy of a file you added. The file stays as it is."""
    number, files = work.arguments["file"], work.view.files
    if work.said("text") is not None:
        return _not_made(replies.TEXT_OR_FILE)
    if form.type not in ("sheet", "document"):
        return _not_made(replies.NOT_FROM_FILE)
    if type(number) is not int or not 1 <= number <= len(files):
        return _not_made(replies.NO_FILE.format(number=number))
    file = files[number - 1]
    made = await _text_of(work, form, file)
    if isinstance(made, Failure):
        return _failed(made, replies.NOTHING_MADE)
    if isinstance(made, str):
        return _not_made(made)
    title = work.said("title") or file_title(file)
    told = replies.from_file_text(form.type, file.name, made.left_out)
    told += _rules(work, form.type)
    if isinstance(made, SheetText) and made.tabs:
        # A file with several tabs is one here too.
        return await _make_of(work, form, title, made.text, told, made.tabs)
    return await _make_of(work, form, title, made.text, told)


async def _text_of(
    work: _Call, form: ArtifactForm, file: AttachedFile
) -> SheetText | FileText | str | Failure:
    if form.type == "sheet":
        return await file_into_sheet(work.artifacts.workbooks, work.blobs, file)
    return await file_into_document(work.artifacts.words, form, work.blobs, file)


async def _make_of(
    work: _Call,
    form: ArtifactForm,
    title: str,
    text: str,
    told: str = "",
    tabs: Sequence[tuple[str, int]] = (),
) -> _Did:
    """Make an artifact of its text. `told`, of a file, is said after what was saved.

    `tabs` has the tabs of a file with several, as `in_tabs` takes them.
    """
    look = _look(PLAIN, work)
    if isinstance(look, str):
        return _not_made(look)
    # The text of a long file takes seconds, in which the service must do other
    # things.
    new_id = part_ids(work.part_id)
    parts = await asyncio.to_thread(form.read, text, new_id)
    if isinstance(parts, Unreadable):
        return _not_made("\n".join(parts.problems))
    if tabs:
        parts = in_tabs(parts, tabs, form.type, new_id)
        form = TabbedForm(work.artifacts.forms, form.type)
    artifact_id = artifact_id_for(work.key)
    new = NewArtifact(
        artifact_id=artifact_id,
        type=form.type,
        title=_one_line(title),
        look=look,
        parts=parts,
        by=work.by,
        asker=run_asker(work.kept_here),
        outside=work.outside,
    )
    saved = await work.artifacts.store.make(new)
    if isinstance(saved, Failure):
        return _failed(saved, replies.NOTHING_MADE)
    now_kept = await _keep(work, form, artifact_id)
    if isinstance(now_kept, Failure):
        return _Did(now_kept)
    told = "\n".join(filter(None, (told, now_kept)))
    return await _saved(work, form, artifact_id, saved, "made", told=told)


async def _keep(work: _Call, form: ArtifactForm, artifact_id: str) -> str | Failure:
    """Make a page of rows the job's own when its run made it, and say so."""
    if work.job is None or form.type != "page":
        return ""
    kept = await work.job.keep(work.artifacts.library, artifact_id)
    if isinstance(kept, Failure):
        return kept
    return replies.NOW_THE_JOBS if kept else ""


def _not_made(why: str) -> _Did:
    return _Did(refusal_of(replies.refused(why, replies.NOTHING_MADE)))


def _look(look: Look, work: _Call) -> Look | str:
    return look_with(look, work.look())


def _one_line(title: str) -> str:
    return " ".join(title.split())


# --- change


def _not_opened(opened: ToolResult | Failure) -> _Did:
    if isinstance(opened, Failure):
        return _Did(opened)
    text = replies.refused(opened.text, replies.NOTHING_CHANGED)
    return _Did(replace(opened, text=text))


@dataclass(frozen=True, slots=True)
class _Change:
    """A change worked out and allowed: its edits, and what of yours they left.

    `look_ups` holds what a sheet was filled with, and `told` is said of it.
    """

    head: ArtifactHead
    form: ArtifactForm
    before: ArtifactAt
    apart: Since
    edited: Edited
    yours: tuple[KeptYours, ...]
    look_ups: tuple[SavedLookUp, ...] = ()
    told: str = ""


async def _change(work: _Call, kept: JsonObject) -> _Did:
    change = await _worked_out(work, kept)
    if isinstance(change, _Did):
        return change
    head, edits = change.head, change.edited.edits
    if not edits and not change.look_ups:
        return _nothing_left(work, change)
    pages = await _keep_pages_of(work, head)
    if pages is not None:
        return _Did(pages)
    saved = await work.artifacts.store.save(
        ArtifactChange(
            artifact_id=head.artifact_id,
            change_id=work.key,
            edits=edits,
            by=work.by,
            # A kept one that this run may read stays kept, whoever writes in it.
            asker=run_asker(work.kept_here or head.kept_here),
            outside=work.outside,
            line=replies.version_line(
                change.edited.at, change.form, edited_parts(edits)
            ),
            look_ups=change.look_ups,
        )
    )
    if isinstance(saved, Failure):
        return _failed(saved, replies.NOTHING_CHANGED)
    if not (saved.parts or saved.title or saved.look):
        return _nothing_left(work, change)
    return await _saved_change(work, change, saved)


async def _keep_pages_of(work: _Call, head: ArtifactHead) -> Failure | None:
    """Keep the pages that show the sheet on this Mac, before the sheet is.

    A page that isn't kept gets no rows of a sheet that is, so the page would
    stand empty from the first row that a model on this Mac wrote.
    """
    if head.kept_here or not work.kept_here:
        return None
    library, sheet_id = work.artifacts.library, head.artifact_id
    pages = await library.with_setting(SHEET_SETTING, sheet_id, kept_here=False)
    if isinstance(pages, Failure):
        return pages
    for page in pages:
        only_the_mark = ArtifactChange(
            artifact_id=page.artifact_id,
            change_id=work.key,
            edits=(),
            by=work.by,
            asker=run_asker(work.kept_here),
            outside=False,
        )
        saved = await work.artifacts.store.save(only_the_mark)
        if isinstance(saved, Failure):
            return saved
    return None


async def _saved_change(work: _Call, change: _Change, saved: SavedVersion) -> _Did:
    """Say what was saved, and what of yours was left as it was."""
    yours = change.yours
    gone = replies.taken_out(change.before, change.edited.at, change.form)
    aside = replies.Aside(sorted(change.apart.changed), change.edited.not_made, gone)
    told = "\n".join(filter(None, (change.told, replies.kept_yours_text(yours))))
    artifact_id = change.head.artifact_id
    did = await _saved(
        work, change.form, artifact_id, saved, "changed", aside, told=told
    )
    if did.saved is None or not yours:
        return did
    return replace(
        did,
        saved={**did.saved, "kept_yours": saved_kept(yours)},
        disagrees=disagreements_in(yours, change.before),
    )


async def _worked_out(work: _Call, kept: JsonObject) -> _Change | _Did:
    """Give the change a call asks for, or what to answer when there is none."""
    opened = await _opened(work)
    if not isinstance(opened, tuple):
        return _not_opened(opened)
    head, form = opened
    read = await _versions(work, head, kept)
    if isinstance(read, Failure):
        return _Did(read)
    if isinstance(read, str):
        return _not_changed(read)
    now, apart = read
    look_ups, told = tuple[SavedLookUp, ...](), ""
    if work.name == FILL_SHEET:
        fill = await _fill(work, now)
        if isinstance(fill, SheetFill):
            look_ups, told = (fill.look_up,), replies.filled_text(fill.filled)
        edited = fill.filled.edited if isinstance(fill, SheetFill) else fill
    elif kept.get(_ROWS_ONLY) and _asks_for_more_than_rows(work, now):
        edited = Refused(replies.ROWS_ONLY)
    else:
        edited = await _edited(work, form, now, apart)
    if isinstance(edited, Edited):
        edited = await _allowed(work, kept, now, edited)
    if isinstance(edited, Failure):
        return _failed(edited, replies.NOTHING_CHANGED)
    if isinstance(edited, Refused):
        # Why it was refused can name a column, which may be a stranger's words.
        refused = refusal_of(replies.refused(edited.why, replies.NOTHING_CHANGED))
        return _Did(replace(refused, clean=not head.outside))
    allowed, yours = edited
    return _Change(head, form, now, apart, allowed, yours, look_ups, told)


def _asks_for_more_than_rows(work: _Call, now: ArtifactAt) -> bool:
    """Say whether a call asks for what no run of the job may change, by its look.

    Asked before the change is worked out, or a run hears first that its colors
    are hard to read and tries others, and then tells you the wrong reason.
    """
    title = work.said("title")
    if title is not None and _one_line(title) != now.head.title:
        return True
    return _look(now.look, work) != now.look


async def _fill(work: _Call, now: ArtifactAt) -> SheetFill | Refused | Failure:
    """Work out what the named look-up of the run changes in the sheet."""
    kept = await work.artifacts.library.look_ups(now.head.artifact_id)
    if isinstance(kept, Failure):
        return kept
    call = FillCall(work.by.session_id, work.arguments, work.log, work.blobs, kept)
    return await sheet_fill(
        call, work.artifacts.forms, now, work.zone, part_ids(work.part_id)
    )


def _nothing_left(work: _Call, change: _Change) -> _Did:
    """Say why a change changes nothing: none fits, or it is so, or it is yours."""
    not_made = "\n".join(change.edited.not_made)
    if not change.yours and not change.look_ups:
        already = replies.says_already(work.arguments.get("changes"))
        return _not_changed(not_made or already)
    # Not a refusal: a job that found nothing new, or whose rows you all corrected,
    # did what it should.
    yours = replies.kept_yours_text(change.yours) or replies.SAYS_THAT_ALREADY
    told = "\n".join(
        filter(None, (replies.NOTHING_CHANGED, change.told, not_made, yours))
    )
    return _Did(_told(told), disagrees=disagreements_in(change.yours, change.before))


async def _allowed(
    work: _Call, kept: JsonObject, now: ArtifactAt, edited: Edited
) -> tuple[Edited, tuple[KeptYours, ...]] | Refused | Failure:
    """Give the edits a run may save, and what of yours they would have undone.

    Only a job's own run is held to this. What you ask for in a chat may write
    over what you typed. It is worked out on the version the first run saw, so
    after a kill the same is left out.
    """
    if kept.get(_ROWS_ONLY) and not changes_only_rows(edited.edits, now):
        return Refused(replies.ROWS_ONLY)
    if work.job is None or "sheet" not in types_in(now, None):
        return edited, ()
    hand = await work.artifacts.library.your_hand(now.head.artifact_id, now.version)
    if isinstance(hand, Failure):
        return hand
    left = left_as_yours(edited.edits, now, hand)
    return replace(edited, at=with_edits(now, left.edits), edits=left.edits), left.kept


def _not_changed(why: str) -> _Did:
    return _Did(refusal_of(replies.refused(why, replies.NOTHING_CHANGED)))


async def _versions(
    work: _Call, head: ArtifactHead, kept: JsonObject
) -> tuple[ArtifactAt, Since] | str | Failure:
    """Give the artifact to change, and what others did since the model read it."""
    library = work.artifacts.library
    version = kept.get(_VERSION, head.version)
    # A filling says nothing of what is there, so it needs to have read nothing.
    read = version if work.name == FILL_SHEET else work.arguments["version"]
    if type(read) is not int or type(version) is not int:
        raise ValueError("a version is a whole number")
    if read > version:
        return f"There is no version {read}. The newest is {version}."
    now = await library.get_at(head.artifact_id, version)
    before = now if read == version else await library.get_at(head.artifact_id, read)
    for each in (now, before):
        if isinstance(each, Failure):
            return each
    if not isinstance(now, ArtifactAt) or not isinstance(before, ArtifactAt):
        return replies.CHANGED_MEANWHILE
    # The title is not kept by version, so the one of the first run is used.
    title = str(kept.get(_TITLE, head.title))
    now = replace(now, head=replace(now.head, title=title))
    return now, since(before, now)


async def _edited(
    work: _Call, form: ArtifactForm, now: ArtifactAt, apart: Since
) -> Edited | Refused | Failure:
    changes, title = work.arguments.get("changes"), work.said("title")
    asked = changes if isinstance(changes, list) else []
    edits, read_at = list[ArtifactEdit](), apart.before.version
    if title is not None and _one_line(title) != now.head.title:
        renamed = await _renamed(work, now, apart)
        if renamed is not None:
            return renamed
        edits.append(SetTitle(now.head.title, _one_line(title)))
    look = _look(now.look, work)
    if isinstance(look, str):
        return Refused(look)
    if other := look_changed(apart.before.look, now.look, work.look()):
        return Refused(replies.LOOK_CHANGED.format(name=other, version=read_at))
    if faults := new_look_faults(now.look, look):
        return Refused(replies.look_refused(faults))
    if look != now.look:
        edits.append(SetLook(now.version, look))
    changes_asked = [each for each in asked if isinstance(each, dict)]
    if how := _how_to_write_tabs(work, changes_asked):
        return Refused(how)
    done = await edits_that_fit(
        work.artifacts.forms,
        with_edits(now, edits),
        apart,
        changes_asked,
        part_ids(work.part_id),
    )
    if isinstance(done, Edited):
        return replace(done, edits=(*edits, *done.edits))
    return done


def _how_to_write_tabs(work: _Call, changes: Sequence[JsonObject]) -> str:
    """Tell how to write a tab that is asked for without its text, as `make` does.

    The app adds one with nothing in it, for you to type in. A model that did
    would leave you an empty tab.
    """
    asked = [
        work.artifacts.forms.get(cast(ArtifactType, each.get("type")))
        for each in changes
        if each.get("do") == "add_tab" and "text" not in each
    ]
    told = [replies.HOW.format(how=form.how_to) for form in asked if form]
    return "\n\n".join((*told, replies.ADD_IT_NOW)) if told else ""


async def _renamed(
    work: _Call, now: ArtifactAt, apart: Since
) -> Refused | Failure | None:
    """Refuse a new title when the artifact got another since the model read it."""
    versions = await work.artifacts.library.versions(now.head.artifact_id)
    if isinstance(versions, Failure):
        return versions
    read_at = apart.before.version
    # A version after `now` is this very call's, saved before a kill.
    if not any(read_at < v.version <= now.version and v.titled for v in versions):
        return None
    return Refused(replies.RENAMED.format(version=read_at))


async def _go_back(work: _Call, kept: JsonObject) -> _Did:
    """Save an earlier version again. The store puts it back, and no model writes it."""
    opened = await _opened(work)
    if not isinstance(opened, tuple):
        return _not_opened(opened)
    head, form = opened
    if any(name in work.arguments for name in ("changes", "title", "look")):
        return _not_changed(replies.BACK_ALONE)
    if kept.get(_ROWS_ONLY):
        return _not_changed(replies.ROWS_ONLY)
    to = work.arguments["back_to"]
    read = work.arguments["version"]
    if type(read) is not int or type(to) is not int:
        raise ValueError("a version is a whole number")
    went = await go_back(
        work.artifacts.library,
        work.jobs,
        head,
        to,
        read,
        partial(_put_back, work, head.kept_here),
    )
    if isinstance(went, Failure):
        return _failed(went, replies.NOTHING_CHANGED)
    if not went.changed:
        return _not_changed(replies.SAYS_THAT_ALREADY)
    said = replies.LAYOUT_BACK if went.rows_stay else replies.WENT_BACK
    told, saved = said.format(to=to), went.saved
    return await _saved(work, form, head.artifact_id, saved, "changed", told=told)


async def _put_back(
    work: _Call, kept_here: bool, artifact_id: str, edit: GoBack | GoBackLayout
) -> SavedVersion | Failure:
    return await work.artifacts.store.save(
        ArtifactChange(
            artifact_id=artifact_id,
            change_id=work.key,
            edits=(edit,),
            by=work.by,
            # A kept one that this run may read stays kept, whoever writes in it.
            asker=run_asker(work.kept_here or kept_here),
            outside=work.outside,
        )
    )


# --- after a save


def _failed(failure: Failure, nothing: str) -> _Did:
    # The store names what a model can put right, such as a part too large. A
    # part changed since the read is told in words that say what to do.
    if (failure.detail or {}).get("check") == "part_changed":
        return _Did(refusal_of(replies.refused(replies.CHANGED_MEANWHILE, nothing)))
    if failure.kind in ("invalid_input", "too_large"):
        return _Did(refusal_of(replies.refused(failure.message, nothing)))
    return _Did(failure)


async def _saved(
    work: _Call,
    form: ArtifactForm,
    artifact_id: str,
    saved: SavedVersion,
    what: str,
    aside: replies.Aside = replies.NOTHING_ASIDE,
    told: str = "",
) -> _Did:
    """Say what was saved, and what code finds wrong in it."""
    fact: dict[str, JsonValue] = {
        "id": artifact_id,
        "version": saved.version,
        "what": what,
    }
    at = await work.artifacts.library.get_at(artifact_id, saved.version)
    if not isinstance(at, ArtifactAt):
        # It is saved all the same, and the model must know that.
        text = f"Saved {artifact_id} as version {saved.version}. Read it for the ids."
        return _Did(_told(text), fact)
    fact["type"] = at.head.type
    lines = [replies.saved_text(at, form, saved.parts, aside), told]
    results = await form.results(at)
    if not isinstance(results, Failure):
        # A sheet that can't be worked out is told of as one not checked.
        lines.append(replies.results_text(results))
    if "back_to" not in work.arguments:
        # An earlier version is wanted as it was, with what was wrong in it.
        # `_edited` refuses a look with a new fault, so after a change each one is old.
        # Told of it every time, a model altered a color nobody had asked about.
        look = look_faults(at.look) if what == "made" else ()
        lines.append(await _faults(work, form, at, look))
        if not told:
            # The words of a file are not the model's to check.
            lines.append(_read_again(work, form, at, saved.parts))
    text = "\n".join(filter(None, lines))
    return _Did(_told(text, at.head.outside), fact)


def _saving(view: RunView) -> list[CallRecord]:
    """Give the run's calls whose results are the harness's own words.

    A page or a file could repeat those words, and must not pass for them.
    """
    return [call for call in view.calls if call.key[0] in _WRITES]


def _read_again(
    work: _Call, form: ArtifactForm, at: ArtifactAt, parts: Sequence[str]
) -> str:
    """Ask for a second reading of a text the first time a run writes much of one."""
    view, head = work.view, at.head
    # Of an artifact with tabs, only what stands in tabs of these types.
    twice = [
        part for part in parts if replies.READ_TWICE.issuperset(types_in(at, part))
    ]
    text = form.written(at, twice) if twice else ""
    if len(text) < _MUCH:
        return ""
    if replies.was_read_again(_saving(view), head.artifact_id):
        return ""
    given = [words for _, words in view.your_words]
    if view.stamp is not None:
        # The model is told the day, and a report often names its year.
        given.append(str(datetime.fromisoformat(view.stamp.sent_at).year))
    # How to write one is told by the first call, with made-up numbers in it,
    # and what a change answers repeats what the model wrote.
    given += [
        replies.result_text(call) for call in view.calls if call.key[0] not in _WRITES
    ]
    return replies.read_again_text(not_given(text, given))


async def _faults(
    work: _Call, form: ArtifactForm, at: ArtifactAt, look: Sequence[str]
) -> str:
    """Say what is wrong in what was saved, after `look`, what is wrong in its look."""
    found = await form.faults(at)
    rounds = replies.rounds_told(_saving(work.view), at.head.artifact_id)
    if isinstance(found, Failure):
        # The look needs no check of the form's, and is told of only this once.
        unchecked = replies.not_checked_text(found.kind)
        return "\n".join(filter(None, (replies.faults_text(look, rounds), unchecked)))
    return replies.faults_text((*look, *found), rounds)


# --- read and find


async def _read(work: _Call) -> ToolResult | Failure:
    opened = await _opened(work)
    if isinstance(opened, ToolResult):
        # Not a refusal: what the next read asks for may be there.
        return replace(opened, refused=None)
    if isinstance(opened, Failure):
        return opened
    head, form = opened
    at = await work.artifacts.library.get(head.artifact_id)
    if isinstance(at, Failure):
        return at
    part = work.said("part")
    if at is None:
        return _not_there(replies.DELETED.format(id=head.artifact_id))
    if part is not None and all(each.part_id != part for each in at.parts):
        return _not_there(replies.NO_PART.format(id=head.artifact_id, part=part))
    shown = await form.shown(at, part)
    if isinstance(shown, Failure):
        return shown
    earlier = "" if part is not None else await _earlier(work, at)
    if isinstance(earlier, Failure):
        return earlier
    rules = _rules(work, *types_in(at, part)) + _how_to_follow(work, at)
    text = f"{replies.headed(at)}{earlier}\n\n{shown}{rules}"
    return _told(text, at.head.outside)


async def _earlier(work: _Call, at: ArtifactAt) -> str | Failure:
    """List the versions before this one, for a model that is to go back to one."""
    versions = await work.artifacts.library.versions(at.head.artifact_id)
    if isinstance(versions, Failure):
        return versions
    before = [each for each in history(versions) if each.version < at.version]
    return replies.earlier_text(before, work.zone)


def _rules(work: _Call, *types: ArtifactType) -> str:
    """Give the rules for the types that need them, once in a run."""
    told = ""
    for each in dict.fromkeys(types):
        how = work.artifacts.forms[each].how_to
        if each in replies.TOLD_WITH_READING and not replies.was_told(
            work.view.calls, how
        ):
            told += f"\n\n{replies.HOW_IT_IS_WRITTEN}\n{how}"
    return told


def _how_to_follow(work: _Call, at: ArtifactAt) -> str:
    """Tell once in a run how a document's number follows the sheet beside it."""
    told = replies.FOLLOWS_A_SHEET
    if not {"document", "sheet"} <= set(types_in(at, None)):
        return ""
    return "" if replies.was_told(work.view.calls, told) else f"\n\n{told}"


async def _find(work: _Call) -> ToolResult | Failure:
    words = work.said("words")
    if words is None or not words.strip():
        return await _newest(work)
    return await _holding(work, words)


async def _newest(work: _Call) -> ToolResult | Failure:
    """List the newest artifacts."""
    every = await work.artifacts.library.all(kept_here=True)
    if isinstance(every, Failure):
        return every
    hidden = await _hidden_among(work, every)
    if isinstance(hidden, Failure):
        return hidden
    shown = [each for each in every if each not in hidden][:_MOST_FOUND]
    told = _told(replies.heads_text(shown), any(each.outside for each in shown))
    return replace(told, left_out=named(hidden[:_MOST_FOUND]))


async def _holding(work: _Call, words: str) -> ToolResult | Failure:
    """List the artifacts that hold the words."""
    library = work.artifacts.library
    found = await library.find(words, _MOST_FOUND, work.kept_here)
    # Asked apart, so that those kept on this Mac take no other's place.
    every = await library.find(words, _MOST_FOUND, kept_here=True)
    if isinstance(found, Failure):
        return found
    if isinstance(every, Failure):
        return every
    hidden = await _hidden_among(work, [each.head for each in every])
    if isinstance(hidden, Failure):
        return hidden
    own = [e for e in every if e not in found and e.head.kept_here]
    hits = (*found, *(each for each in own if each.head not in hidden))[:_MOST_FOUND]
    told = _told(replies.found_text(hits), any(each.head.outside for each in hits))
    return replace(told, left_out=named(hidden))


async def _hidden_among(
    work: _Call, heads: Sequence[ArtifactHead]
) -> list[ArtifactHead] | Failure:
    """Give those of `heads` that the call's run may not know of."""
    hidden = list[ArtifactHead]()
    for head in heads:
        known = await _may_read(work, head)
        if isinstance(known, Failure):
            return known
        if not known:
            hidden.append(head)
    return hidden
