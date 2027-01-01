"""Carries out one call of an artifact tool: make, read, change or find.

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
from lamplighter.core.artifact_parts import ArtifactParts
from lamplighter.core.artifact_tabs import in_tabs, types_in
from lamplighter.core.artifact_tools import (
    CHANGE_ARTIFACT,
    FIND_ARTIFACTS,
    MAKE_ARTIFACT,
)
from lamplighter.core.core_call import CoreCall, CoreDone, run_in_core
from lamplighter.core.event_types import TOOL_RESULT
from lamplighter.core.file_into_document import FileText, file_into_document
from lamplighter.core.file_into_sheet import file_into_sheet, file_title
from lamplighter.core.given_numbers import not_given
from lamplighter.core.live_path import live_path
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
    JsonObject,
    JsonValue,
    LeftOut,
    Look,
    NewArtifact,
    SavedVersion,
    SetLook,
    SetTitle,
    ToolEntry,
    ToolResult,
    Unreadable,
    artifact_id_for,
    artifact_part_id_for,
    effect_key,
    is_artifact_id,
    run_asker,
)

# The most a search or a list gives.
_MOST_FOUND = 20
# From this many characters on, new text is worth the time of a second reading.
_MUCH = 600
_WRITES = (MAKE_ARTIFACT, CHANGE_ARTIFACT)
_VERSION, _TITLE = "artifact_version", "artifact_title"


@dataclass(frozen=True, slots=True)
class _Call:
    """What the work of one call reads, worked out once.

    `outside` says the session had read text from outside before the call, so
    what the call saves may hold some.
    """

    key: str
    reply_seq: int
    by: ByRun
    arguments: JsonObject
    private: bool
    outside: bool
    session_id: str
    view: RunView
    artifacts: ArtifactParts
    blobs: BlobStore
    log: EventLog
    zone: tzinfo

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
    """What a call gave, and the version it saved when it saved one."""

    result: ToolResult | Failure
    saved: JsonObject | None = None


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
    work = _Call(
        key=effect_key(session_id, call.reply_seq, call.place, 0),
        reply_seq=call.reply_seq,
        by=ByRun(session_id, open_run_id(view)),
        arguments=arguments,
        private=spec.private or view.private,
        outside=tainted_at(view.tainted_from, call.reply_seq),
        session_id=session_id,
        view=view,
        artifacts=artifacts,
        blobs=deps.blobs,
        log=deps.log,
        zone=deps.zone() or UTC,
    )
    kept = await _kept(call, work)
    if isinstance(kept, Failure):
        return kept

    async def done() -> CoreDone:
        did = await _work(call.call.name, work, kept)
        payload = await tool_payload(view, call, entry, did.result, deps)
        if did.saved is not None:
            payload = {**payload, "artifact": did.saved}
        return CoreDone(payload)

    asked = CoreCall(session_id, call, entry, decision, kept)
    return await run_in_core(asked, view, deps, done)


async def _kept(call: OpenCall, work: _Call) -> JsonObject | Failure:
    """Give what a change is worked out on: the version and the title now.

    A call that ran before a kill has them in its intent.
    """
    if call.call.name != CHANGE_ARTIFACT:
        return {}
    if call.intents:
        first = call.intents[0].payload
        return {name: first[name] for name in (_VERSION, _TITLE) if name in first}
    head = await _head(work)
    if isinstance(head, Failure):
        return head
    if not isinstance(head, ArtifactHead):
        return {}
    return {_VERSION: head.version, _TITLE: head.title}


async def _work(name: str, work: _Call, kept: JsonObject) -> _Did:
    if name == MAKE_ARTIFACT:
        return await _make(work)
    if name == CHANGE_ARTIFACT and "back_to" in work.arguments:
        return await _go_back(work)
    if name == CHANGE_ARTIFACT:
        return await _change(work, kept)
    if name == FIND_ARTIFACTS:
        return _Did(await _find(work))
    return _Did(await _read(work))


def _told(text: str, outside: bool = False) -> ToolResult:
    return ToolResult(text, is_error=False, effect="none", clean=not outside)


async def _hidden(work: _Call, head: ArtifactHead) -> ToolResult | Failure:
    """Give the answer for one the run may not read. Its name is for you alone.

    The model is told what it would be told of one that never was, but for one
    whose id the chat has already.
    """
    has_id = await _has_id_of(work, head)
    if isinstance(has_id, Failure):
        return has_id
    why = replies.CLOSED_SINCE if has_id else replies.NO_SUCH
    return replace(_no(why.format(id=head.artifact_id)), left_out=_named([head]))


async def _has_id_of(work: _Call, head: ArtifactHead) -> bool | Failure:
    """Say whether the chat wrote in the artifact, or you let it read it once."""
    if ("artifact", head.artifact_id) in work.view.sent_out:
        return True
    versions = await work.artifacts.library.versions(head.artifact_id)
    if isinstance(versions, Failure):
        return versions
    return any(
        isinstance(each.by, ByRun) and each.by.session_id == work.session_id
        for each in versions
    )


def _named(heads: Sequence[ArtifactHead]) -> tuple[LeftOut, ...]:
    return tuple(LeftOut("artifact", each.artifact_id, each.title) for each in heads)


def _no(text: str) -> ToolResult:
    # Every such text is the harness's own, but for words the model itself
    # just sent and the ids it asked for.
    return ToolResult(text, is_error=True, effect="none", clean=True, refused=True)


def _not_there(text: str) -> ToolResult:
    # Not a refusal: what the next read asks for may be there.
    return ToolResult(text, is_error=True, effect="none", clean=True)


async def _head(work: _Call) -> ArtifactHead | ToolResult | Failure:
    """Give what the call's artifact is, or the answer for one it can't have.

    One kept on this Mac looks to a run on another model as if it had never
    been made, unless its chat has the id.
    """
    artifact_id = work.said("id") or ""
    if not is_artifact_id(artifact_id):
        return _no(replies.MADE_UP_ID.format(id=artifact_id))
    head = await work.artifacts.library.head(artifact_id)
    if isinstance(head, Failure):
        return head
    if head is None:
        return _no(replies.NO_SUCH.format(id=artifact_id))
    known = await _may_read(work, head)
    if isinstance(known, Failure):
        return known
    if head.deleted_at is not None:
        # The name of a deleted one is not shown, so it is not left out by name.
        gone = replies.DELETED if known else replies.NO_SUCH
        return _no(gone.format(id=artifact_id))
    return head if known else await _hidden(work, head)


async def _may_read(work: _Call, head: ArtifactHead) -> bool | Failure:
    reader = ArtifactReader(work.session_id, work.private, work.view.sent_out)
    return await may_know_artifact(work.artifacts, head, reader, work.log)


async def _opened(
    work: _Call,
) -> tuple[ArtifactHead, ArtifactForm] | ToolResult | Failure:
    """Give the call's artifact with its form, or why it can't be opened."""
    head = await _head(work)
    if not isinstance(head, ArtifactHead):
        return head
    if head.type not in work.artifacts.forms:
        return _no(replies.NO_FORM.format(type=head.type))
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
        asker=run_asker(work.private),
        outside=work.outside,
    )
    saved = await work.artifacts.store.make(new)
    if isinstance(saved, Failure):
        return _failed(saved, replies.NOTHING_MADE)
    return await _saved(work, form, artifact_id, saved, "made", told=told)


def _not_made(why: str) -> _Did:
    return _Did(_no(replies.refused(why, replies.NOTHING_MADE)))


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


async def _change(work: _Call, kept: JsonObject) -> _Did:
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
    edited = await _edited(work, form, now, apart)
    if isinstance(edited, Failure):
        return _failed(edited, replies.NOTHING_CHANGED)
    if isinstance(edited, Refused):
        # Why it was refused can name a column, which may be a stranger's words.
        refused = _no(replies.refused(edited.why, replies.NOTHING_CHANGED))
        return _Did(replace(refused, clean=not head.outside))
    if not edited.edits:
        why = "\n".join(edited.not_made)
        return _not_changed(why or replies.says_already(work.arguments.get("changes")))
    changed = edited_parts(edited.edits)
    saved = await work.artifacts.store.save(
        ArtifactChange(
            artifact_id=head.artifact_id,
            change_id=work.key,
            edits=edited.edits,
            by=work.by,
            # A kept one that this run may read stays kept, whoever writes in it.
            asker=run_asker(work.private or head.private),
            outside=work.outside,
            line=replies.version_line(edited.at, form, changed),
        )
    )
    if isinstance(saved, Failure):
        return _failed(saved, replies.NOTHING_CHANGED)
    if not (saved.parts or saved.title or saved.look):
        return _not_changed(replies.SAYS_THAT_ALREADY)
    gone = replies.taken_out(now, edited.at, form)
    aside = replies.Aside(sorted(apart.changed), edited.not_made, gone)
    return await _saved(work, form, head.artifact_id, saved, "changed", aside)


def _not_changed(why: str) -> _Did:
    return _Did(_no(replies.refused(why, replies.NOTHING_CHANGED)))


async def _versions(
    work: _Call, head: ArtifactHead, kept: JsonObject
) -> tuple[ArtifactAt, Since] | str | Failure:
    """Give the artifact to change, and what others did since the model read it."""
    library, read = work.artifacts.library, work.arguments["version"]
    version = kept.get(_VERSION, head.version)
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


async def _go_back(work: _Call) -> _Did:
    """Save an earlier version again. The store puts it back, and no model writes it."""
    opened = await _opened(work)
    if not isinstance(opened, tuple):
        return _not_opened(opened)
    head, form = opened
    if any(name in work.arguments for name in ("changes", "title", "look")):
        return _not_changed(replies.BACK_ALONE)
    to = work.arguments["back_to"]
    read = work.arguments["version"]
    if type(read) is not int or type(to) is not int:
        raise ValueError("a version is a whole number")
    saved = await work.artifacts.store.save(
        ArtifactChange(
            artifact_id=head.artifact_id,
            change_id=work.key,
            edits=(GoBack(to, read),),
            by=work.by,
            asker=run_asker(work.private or head.private),
            outside=work.outside,
        )
    )
    if isinstance(saved, Failure):
        return _failed(saved, replies.NOTHING_CHANGED)
    if not (saved.parts or saved.look):
        return _not_changed(replies.SAYS_THAT_ALREADY)
    told = replies.WENT_BACK.format(to=to)
    return await _saved(work, form, head.artifact_id, saved, "changed", told=told)


# --- after a save


def _failed(failure: Failure, nothing: str) -> _Did:
    # The store names what a model can put right, such as a part too large. A
    # part changed since the read is told in words that say what to do.
    if (failure.detail or {}).get("check") == "part_changed":
        return _Did(_no(replies.refused(replies.CHANGED_MEANWHILE, nothing)))
    if failure.kind in ("invalid_input", "too_large"):
        return _Did(_no(replies.refused(failure.message, nothing)))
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
        lines.append(await _faults(work, form, at))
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


async def _faults(work: _Call, form: ArtifactForm, at: ArtifactAt) -> str:
    found = await form.faults(at)
    if isinstance(found, Failure):
        return replies.not_checked_text(found.kind)
    rounds = replies.rounds_told(_saving(work.view), at.head.artifact_id)
    return replies.faults_text((*look_faults(at.look), *found), rounds)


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
    every = await work.artifacts.library.all(private=True)
    if isinstance(every, Failure):
        return every
    hidden = await _hidden_among(work, every)
    if isinstance(hidden, Failure):
        return hidden
    shown = [each for each in every if each not in hidden][:_MOST_FOUND]
    told = _told(replies.heads_text(shown), any(each.outside for each in shown))
    return replace(told, left_out=_named(hidden[:_MOST_FOUND]))


async def _holding(work: _Call, words: str) -> ToolResult | Failure:
    """List the artifacts that hold the words."""
    library = work.artifacts.library
    found = await library.find(words, _MOST_FOUND, work.private)
    # Asked apart, so that those kept on this Mac take no other's place.
    every = await library.find(words, _MOST_FOUND, private=True)
    if isinstance(found, Failure):
        return found
    if isinstance(every, Failure):
        return every
    hidden = await _hidden_among(work, [each.head for each in every])
    if isinstance(hidden, Failure):
        return hidden
    own = [e for e in every if e not in found and e.head.private]
    hits = (*found, *(each for each in own if each.head not in hidden))[:_MOST_FOUND]
    told = _told(replies.found_text(hits), any(each.head.outside for each in hits))
    return replace(told, left_out=_named(hidden))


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
