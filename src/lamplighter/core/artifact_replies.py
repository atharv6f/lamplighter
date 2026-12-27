"""What a model is told after it made, changed or looked for an artifact.

What kept a save from happening always starts with the words that nothing was
saved, so a model never tells you of a change that isn't there.
"""

from collections.abc import Sequence

from lamplighter.core.run_view import CallRecord
from lamplighter.ports import (
    ArtifactAt,
    ArtifactForm,
    ArtifactHead,
    FoundArtifact,
)

NOTHING_MADE = "Nothing was made."
NOTHING_CHANGED = "Nothing was changed."
NO_SUCH = "No artifact has the id {id}. Look for it with find_artifacts."
DELETED = "The user deleted {id}. It can't be read or changed."
NO_FORM = "A {type} can't be read or changed in a chat yet."
NO_PART = "No part of {id} has the id {part}. Read it without a part."
CHANGED_MEANWHILE = "It was changed while this was saved. Read it again."
RENAMED = (
    "Somebody gave it another title since version {version}. Read it again, and leave"
    " the title as it is unless the user asks you again."
)
LOOK_CHANGED = (
    "Somebody changed the look's {name} since version {version}. Leave it as it is,"
    " unless the user asks you again."
)
SAYS_THAT_ALREADY = "It already says that."
NONE_FOUND = "None found. Every word has to be there, so try fewer words."
NONE_YET = "None has been made yet."
_FAULTS = "What is wrong in it:"
# A model that mends the same thing a third time rarely gets it right, and
# each round is another wait.
_MOST_ROUNDS = 2
_MEND = "Put these right with change_artifact."
_LEAVE = "Don't change it again for these. Tell the user which of them are left."
_NOT_CHECKED = "It could not be checked for mistakes ({kind}). Don't say it was."
_RESULTS = "It comes to this now. Work out no other totals yourself:"
_FROM_FILE = "Every row of {name} is in it. The file itself is as it was."
_ADD_THE_REST = (
    "If the user asked for more than a copy, read it and add that now with"
    " change_artifact."
)
_LEFT_OUT = "Tell the user what is not as in the file:"
TEXT_OR_FILE = "Give text or file, and not both."
ONLY_SHEETS = "Only a sheet is made from a file. Read the file, and write the text."
NO_FILE = "There is no file {number} in this chat."
# Parts and results named after a save. More would fill the answer to a whole document.
_MOST_NAMED = 40


def refused(why: str, nothing: str) -> str:
    """Say that nothing was saved, and why."""
    return f"{nothing} {why}"


def headed(at: ArtifactAt) -> str:
    """Name an artifact with its version, as every answer about one starts."""
    head = at.head
    return f'{head.artifact_id}, {head.type}, "{head.title}", version {at.version}.'


def saved_text(
    at: ArtifactAt, form: ArtifactForm, changed: Sequence[str], theirs: Sequence[str]
) -> str:
    """Say what was saved, with the ids of the parts that are new or other now.

    `theirs` are the parts somebody else changed since the model read it.
    """
    lines = [f"Saved. {headed(at)}"]
    lines += _named(at, form, changed, "Parts written now:")
    lines += _named(at, form, theirs, "Changed by somebody else since you read it:")
    return "\n".join(lines)


def _named(
    at: ArtifactAt, form: ArtifactForm, parts: Sequence[str], title: str
) -> list[str]:
    wanted = set(parts)
    there = [part for part in at.parts if part.part_id in wanted]
    if not there:
        return []
    lines = [
        f"- {part.part_id} {form.word(part)}: {form.label(at, part.part_id)}"
        for part in there[:_MOST_NAMED]
    ]
    if len(there) > _MOST_NAMED:
        lines.append(f"- and {len(there) - _MOST_NAMED} more. Read it for their ids.")
    return [title, *lines]


def results_text(results: Sequence[str]) -> str:
    """Say what the artifact works out, so that a model doesn't do it itself."""
    if not results:
        return ""
    lines = [f"- {result}" for result in results[:_MOST_NAMED]]
    if len(results) > _MOST_NAMED:
        lines.append(f"- and {len(results) - _MOST_NAMED} more. Read it for them.")
    return "\n".join([_RESULTS, *lines])


def from_file_text(name: str, left_out: Sequence[str]) -> str:
    """Say that the rows are the file's, and what of it did not come along."""
    lines = [_FROM_FILE.format(name=name)]
    if left_out:
        lines += [_LEFT_OUT, *(f"- {each}" for each in left_out)]
    lines.append(_ADD_THE_REST)
    return "\n".join(lines)


def faults_text(faults: Sequence[str], rounds: int) -> str:
    """Say what is wrong in an artifact, and what to do about it.

    `rounds` is how many saves of it in this run were already told of faults.
    """
    if not faults:
        return ""
    todo = _MEND if rounds < _MOST_ROUNDS else _LEAVE
    return "\n".join([_FAULTS, *(f"- {fault}" for fault in faults), todo])


def not_checked_text(kind: str) -> str:
    """Say that the check for mistakes could not be made."""
    return _NOT_CHECKED.format(kind=kind)


def rounds_told(calls: Sequence[CallRecord], artifact_id: str) -> int:
    """Count the saves of an artifact in this run that were told of faults."""
    return sum(
        call.result is not None
        and _FAULTS in call.result
        and artifact_id in call.result
        for call in calls
    )


def heads_text(heads: Sequence[ArtifactHead]) -> str:
    """List artifacts, one on a line."""
    return "\n".join(_line(head) for head in heads) or NONE_YET


def found_text(found: Sequence[FoundArtifact]) -> str:
    """List what a search found, each with the words around what it found."""
    return "\n".join(_found_line(each) for each in found) or NONE_FOUND


def _found_line(found: FoundArtifact) -> str:
    where = "" if found.part_id is None else f" In {found.part_id}: {found.line}"
    return _line(found.head) + where


def _line(head: ArtifactHead) -> str:
    return (
        f'- {head.artifact_id}, {head.type}, "{head.title}", changed'
        f" {head.changed_at[:10]}."
    )


def version_line(at: ArtifactAt, form: ArtifactForm, changed: Sequence[str]) -> str:
    """Give the short line that Earlier versions shows for a change of parts."""
    wanted = set(changed)
    there = [part.part_id for part in at.parts if part.part_id in wanted]
    if not there:
        return ""
    label = " ".join(form.label(at, there[0]).split())
    # The store takes a line of 256, and a list shows far less of it.
    line = label if len(label) <= 80 else label[:79] + "…"
    return line if len(there) == 1 else f"{line} and {len(there) - 1} more"
