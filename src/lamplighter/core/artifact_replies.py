"""What a model is told after it made, changed or looked for an artifact.

What kept a save from happening always starts with the words that nothing was
saved, so a model never tells you of a change that isn't there.
"""

import json
import re
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import datetime, tzinfo
from itertools import pairwise

from lamplighter.core.artifact_tabs import tab_holding
from lamplighter.core.left_as_yours import KeptYours, written
from lamplighter.core.run_view import CallRecord
from lamplighter.core.shared_words import shown_words
from lamplighter.core.sheet_filling import Filled
from lamplighter.ports import (
    ArtifactAt,
    ArtifactForm,
    ArtifactHead,
    ArtifactPart,
    ArtifactType,
    ArtifactVersion,
    ByYou,
    FoundArtifact,
    JsonValue,
)
from lamplighter.ports.value_rules import is_one_line

NOTHING_MADE = "Nothing was made."
NOTHING_CHANGED = "Nothing was changed."
NO_SUCH = "No artifact has the id {id}. Look for it with find_artifacts."
# Said only of one the chat has the id of already, so it tells the model nothing new
# about what is kept from it. Told that there is none, a model makes a second one.
CLOSED_SINCE = (
    "{id} can't be read or changed in this chat now. It is still there, so never make"
    " another one in its place. Tell the user that they can let you go on with it by"
    " linking it with @ in their next message."
)
# Measured with a model on this Mac: told how to write one, it made up an id and
# changed that. Sent to look for it, it wrote into another chat's artifact.
MADE_UP_ID = (
    '"{id}" is no id. An artifact has one only after make_artifact saved it. To make'
    " a new one, call make_artifact with type, title and text. Never change another"
    " one in its place."
)
MAKE_IT_NOW = (
    "Nothing is made yet, so there is no id. Now call make_artifact with type, title"
    " and text."
)
ADD_IT_NOW = (
    "No tab is added yet. Now call change_artifact again with the same change, and"
    " with text written this way."
)
# Seen in a real chat: a model that took over from another was asked for a change,
# and made a page of the whiteboard that was there. Measured with a model on this Mac:
# without its last words, one asked for a second board said that a chat has only one.
_OTHERS = "Stop first. This chat has these already, also if another model made them:"
_HERE_ALREADY = """\
{others}
{lines}
Does the user want one of them other than it is, in its looks, its order or what is \
in it? Then don't make a new one. Change that one with change_artifact, and it keeps \
its type: do what the type can, and tell the user what it can't. Only if they asked \
for something else, for one more, or named another type: make it now, since a chat can \
have any number. Call make_artifact with type, title and text, and it is saved."""
DELETED = "The user deleted {id}. It can't be read or changed."
NO_FORM = "A {type} can't be read or changed in a chat yet."
NO_PART = "No part of {id} has the id {part}. Read it without a part."
CHANGED_MEANWHILE = "It was changed while this was saved. Read it again."
RENAMED = (
    "Somebody gave it another title since version {version}. Read it again, and leave"
    " the title as it is unless the user asks you again."
)
LOOK_CHANGED = (
    "Somebody changed the look's {name} since version {version}. If the user asked for"
    " this look after that, as in their newest message, read it again and give the look"
    " then. If not, leave it as it is."
)
_KEEPS_LOOK = (
    "The look stays as it was. Keep each color the user named, and choose the others"
    " so that all can be read. If the colors they named can't be read together, tell"
    " them which, and leave the look."
)
HOW = "This is for you alone. The user doesn't see it, so don't speak of it.\n\n{how}"
READ_HOW_FIRST = (
    "You were not told yet how to write one. Read this, then make it again, written"
    " this way."
)
# Measured with a model on this Mac: given all the rules here, it went over a good
# text again for a minute or two and made it worse.
WRITTEN_UNTOLD = (
    "It can stay as you wrote it. Only if you drew a chart with signs, call"
    " make_artifact with the type alone, which says how to write one, and put it"
    " right with change_artifact."
)
# The types whose rules come with the first reading in a run, and with one made from a
# file. A model writes a document's text as it reads it. A sheet has a form of its own,
# and a model that was not told it had four changes refused before one was right. What
# a page can ask Lamplighter to do stands nowhere in its text, and a model that was not
# told it built a button for an email as a link that opens another app.
TOLD_WITH_READING: frozenset[ArtifactType] = frozenset({"sheet", "page"})
HOW_IT_IS_WRITTEN = "How to write it, and any change of it:"
# A model that read a document beside a sheet wrote "=SUM([Budget!Cost])" into the
# document as words, and told the owner that the number was live.
FOLLOWS_A_SHEET = (
    "In a document here, a number that the sheet works out is written as a link to"
    " it, [$1,184](<sheet:Budget!Total>), and then it goes on following the sheet."
    ' That is the tab\'s name, "!", and the name of a number above the table or of a'
    " column with a total. A formula in a document is only words."
)
NOT_MADE = "All but this was changed. Make only this again:"
SAYS_THAT_ALREADY = "It already says that."
# Asked to leave one row plain, a model takes off the row's own color. Where the color
# comes from a mark of the whole table that changes nothing, and it asked again.
_NO_COLOR_OF_ITS_OWN = (
    ' "_mark": null takes off a row\'s own color, and it has none. "_mark": "none"'
    " keeps the color of every mark off it."
)
_ROWS_OWN_COLOR_OFF = re.compile(r'_mark\\*"\s*:\s*(?:null|false)')
BACK_ALONE = "Give back_to alone. Make any other change after it."
WENT_BACK = (
    "It is version {to} again, exactly. Don't change it any further unless asked."
)
LAYOUT_BACK = (
    "It is laid out as in version {to} again, and its rows are as they were just now."
    " Don't change it any further unless asked."
)
NONE_FOUND = "None found. Every word has to be there, so try fewer words."
NONE_YET = "None has been made yet."
# A run that is told only "not allowed" asks the same again with other words.
ROWS_ONLY = (
    "The job keeps this up to date, so a run of it changes only rows: add, change or"
    " take out rows of its sheet. The title, the look, the columns and the page itself"
    " are the user's. If one of them has to change, say so in your answer."
)
NOW_THE_JOBS = (
    "This is now the job's own page. Its next runs change only the rows of its sheet."
)
_FILLED = "Rows in the answer: {rows}."
_NO_KEY = (
    " {count} more had nothing in the key columns and were left out, since nothing"
    " would tell them apart the next time."
)
_KEPT_YOURS = "Left as they were, since the user changed these by hand:"
_FAULTS = "What is wrong in it:"
# A model that mends the same thing a third time rarely gets it right, and
# each round is another wait.
_MOST_ROUNDS = 2
_MEND = "Put these right with change_artifact."
_LEAVE = "Don't change it again for these. Tell the user which of them are left."
_NOT_CHECKED = "It could not be checked for mistakes ({kind}). Don't say it was."
# The types made of sentences, which code can't check.
READ_TWICE: frozenset[ArtifactType] = frozenset({"document"})
# Measured with a model on this Mac. Change it only with a new measurement.
_READ_AGAIN = """\
Before you answer, read it once more against what the user, your tools and what you \
read say. Take every sentence, list item and note, and the names of a table's \
columns: a name such as "Found by" is a claim about everything under it. For each, \
find the fact it rests on. It is wrong when no fact says it, when it says more or \
less than the fact, when it joins two things that no fact joins (because of, depends \
on, so), when it gives a person a task or a role nobody gave them, and when it \
praises. Count, add and compare again, step by step. A view the user asked for may \
stay. So may general advice, with its numbers, such as how deep to plant a seed: it \
needs no fact, so leave it word for word. Put right what is wrong with \
change_artifact, and take out what no fact can put right. If nothing is wrong, \
change nothing. Then answer. Don't say that you checked it."""
_NUMBERS = "Code found these numbers in nothing you were given: {numbers}."
_MOST_NUMBERS = 20
_RESULTS = "It comes to this now. Work out no other totals yourself:"
_FROM_FILE = {
    "sheet": "Every row of {name} is in it. The file itself is as it was.",
    "document": "All the text of {name} is in it. The file itself is as it was.",
}
_ADD_THE_REST = (
    "If the user asked for more than a copy, read it and add that now with"
    " change_artifact."
)
_LEFT_OUT = "Tell the user what is not as in the file:"
TEXT_OR_FILE = "Give text or file, and not both."
NOT_FROM_FILE = (
    "Only a sheet and a document are made from a file."
    " Read the file, and write the text."
)
NO_FILE = "There is no file {number} in this chat."
# Parts and results named after a save. More would fill the answer to a whole document.
_MOST_NAMED = 40
_MADE_OF_PIECES: frozenset[ArtifactType] = frozenset({"sheet", "whiteboard"})
_EARLIER = "Earlier versions, for back_to in change_artifact:"
# A longer list is in the app. Each line is read by every model that reads one.
_MOST_EARLIER = 8


@dataclass(frozen=True, slots=True)
class Aside:
    """What a model must hear of beside what a change of its saved.

    `theirs` are the parts somebody else changed since it read the artifact,
    and `not_made` says why of each change that was not made. `gone` names what
    was taken out.
    """

    theirs: Sequence[str] = ()
    not_made: Sequence[str] = ()
    gone: Sequence[str] = ()


NOTHING_ASIDE = Aside()


def refused(why: str, nothing: str) -> str:
    """Say that nothing was saved, and why."""
    return f"{nothing} {why}"


def says_already(changes: JsonValue) -> str:
    """Say that changes made no difference, and what to send where that is known."""
    of_its_own = _ROWS_OWN_COLOR_OFF.search(json.dumps(changes))
    return SAYS_THAT_ALREADY + (_NO_COLOR_OF_ITS_OWN if of_its_own else "")


def make_or_change(before: Sequence[ArtifactHead]) -> str:
    """Say what to do once told how to write one. `before` were in the chat already.

    They are named without their titles, which can hold words from outside: this
    stands beside the rules for writing one, which a model must follow.
    """
    if not before:
        return MAKE_IT_NOW
    lines = [f"- {e.artifact_id}, {e.type}, version {e.version}" for e in before]
    return _HERE_ALREADY.format(others=_OTHERS, lines="\n".join(lines))


def names_others(calls: Sequence[CallRecord]) -> bool:
    """Say whether an answer to one of the calls names what the chat had before."""
    return was_told(calls, _OTHERS)


def look_refused(faults: Sequence[str]) -> str:
    """Say why a look isn't given to an artifact, and what can be done."""
    return "\n".join([*faults, _KEEPS_LOOK])


def headed(at: ArtifactAt) -> str:
    """Name an artifact with its version, as every answer about one starts."""
    head = at.head
    return f'{head.artifact_id}, {head.type}, "{head.title}", version {at.version}.'


def saved_text(
    at: ArtifactAt, form: ArtifactForm, changed: Sequence[str], aside: Aside
) -> str:
    """Say what was saved, with the ids of the parts that are new or other now."""
    lines = [f"Saved. {headed(at)}"]
    if aside.not_made:
        lines += [NOT_MADE, *aside.not_made]
    lines += _named(at, form, changed, "Parts written now:")
    if aside.gone:
        lines += ["Taken out now:", *aside.gone]
    lines += _named(
        at, form, aside.theirs, "Changed by somebody else since you read it:"
    )
    return "\n".join(lines)


def taken_out(before: ArtifactAt, now: ArtifactAt, form: ArtifactForm) -> list[str]:
    """Name the parts of a sheet or a whiteboard that a change took out.

    Both are often written anew as a whole, and a row or a box left out of the text is
    gone. A model that didn't mean that, and isn't told, can't tell the user.
    """
    here = {part.part_id for part in now.parts}
    gone = [part for part in before.parts if part.part_id not in here]
    gone_too = {part.part_id for part in gone}
    lines = [
        f"- {form.word(before, part)}: {form.label(before, part.part_id)}"
        for part in gone
        if part.parent not in gone_too and _type_of(before, part) in _MADE_OF_PIECES
    ]
    if len(lines) > _MOST_NAMED:
        lines[_MOST_NAMED:] = [f"- and {len(lines) - _MOST_NAMED} more"]
    return lines


def _type_of(at: ArtifactAt, part: ArtifactPart) -> ArtifactType:
    tab = tab_holding(at, part.part_id)
    return at.head.type if tab is None else tab.type


def earlier_text(before: Sequence[ArtifactVersion], zone: tzinfo) -> str:
    """List earlier versions, newest first, with what each one did."""
    if not before:
        return ""
    lines = [_earlier_line(each, zone) for each in before[:_MOST_EARLIER]]
    if len(before) > _MOST_EARLIER:
        # The first one is what "as it was at the start" means.
        lines[-1] = _earlier_line(before[-1], zone)
    return "\n".join(["", _EARLIER, *lines])


def _earlier_line(version: ArtifactVersion, zone: tzinfo) -> str:
    at = datetime.fromisoformat(version.at).astimezone(zone)
    who = "the user" if isinstance(version.by, ByYou) else "you"
    if version.version == 1:
        did = "made it"
    elif version.back_to is not None:
        did = f"went back to {version.back_to}"
    else:
        did = f"changed {version.line or 'it'}"
    return f"- {version.version}, {at:%Y-%m-%d %H:%M}, {who} {did}"


def _named(
    at: ArtifactAt, form: ArtifactForm, parts: Sequence[str], title: str
) -> list[str]:
    wanted = set(parts)
    there = [part for part in at.parts if part.part_id in wanted]
    if not there:
        return []
    places = _places(at, form, wanted)
    lines = [
        f"- {part.part_id} {form.word(at, part)}: {form.label(at, part.part_id)}"
        f"{places.get(part.part_id, '')}"
        for part in there[:_MOST_NAMED]
    ]
    if len(there) > _MOST_NAMED:
        lines.append(f"- and {len(there) - _MOST_NAMED} more. Read it for their ids.")
    return [title, *lines]


def _places(
    at: ArtifactAt, form: ArtifactForm, wanted: Collection[str]
) -> dict[str, str]:
    """Say what each new or moved part stands after now.

    A model that named the wrong part to put it after can see so.
    """
    return {
        part.part_id: f', now after "{form.label(at, before.part_id)}"'
        for before, part in pairwise(at.parts)
        if part.layout_since == at.version and before.part_id not in wanted
    }


def results_text(results: Sequence[str]) -> str:
    """Say what the artifact works out, so that a model doesn't do it itself."""
    if not results:
        return ""
    lines = [f"- {result}" for result in results[:_MOST_NAMED]]
    if len(results) > _MOST_NAMED:
        lines.append(f"- and {len(results) - _MOST_NAMED} more. Read it for them.")
    return "\n".join([_RESULTS, *lines])


def from_file_text(made: str, name: str, left_out: Sequence[str]) -> str:
    """Say that it holds what the file does, and what of it did not come along."""
    lines = [_FROM_FILE[made].format(name=name)]
    if left_out:
        lines += [_LEFT_OUT, *(f"- {each}" for each in left_out)]
    lines.append(_ADD_THE_REST)
    return "\n".join(lines)


def filled_text(done: Filled) -> str:
    """Say how much a look-up put into the table."""
    left_out = "" if not done.without_key else _NO_KEY.format(count=done.without_key)
    return _FILLED.format(rows=done.rows) + left_out


def kept_yours_text(kept: Sequence[KeptYours]) -> str:
    """Say what of the user's own was left alone, so that the answer can say it."""
    if not kept:
        return ""
    lines = [f"- {_kept_line(each)}" for each in kept[:_MOST_NAMED]]
    if len(kept) > _MOST_NAMED:
        lines.append(f"- and {len(kept) - _MOST_NAMED} more.")
    return "\n".join([_KEPT_YOURS, *lines])


def _kept_line(kept: KeptYours) -> str:
    if kept.row is None:
        return f"a row they took out, not added again: {written(kept.found)}"
    if kept.column is None:
        return f"{kept.row}, not taken out"
    yours, found = written(kept.yours), written(kept.found)
    return f"{kept.row}, {kept.column}: {yours}, where you would have put {found}"


def faults_text(faults: Sequence[str], rounds: int) -> str:
    """Say what is wrong in an artifact, and what to do about it.

    `rounds` is how many saves of it in this run were already told of faults.
    """
    if not faults:
        return ""
    todo = _MEND if rounds < _MOST_ROUNDS else _LEAVE
    return "\n".join([_FAULTS, *(f"- {fault}" for fault in faults), todo])


def names_faults(text: str) -> bool:
    """Say whether an answer names what is wrong in what was saved."""
    return f"{_FAULTS}\n- " in text


def read_again_text(strange: Sequence[str]) -> str:
    """Ask for a second reading. `strange` are numbers found in nothing it was given."""
    if not strange:
        return _READ_AGAIN
    named = ", ".join(strange[:_MOST_NUMBERS])
    return f"{_READ_AGAIN}\n{_NUMBERS.format(numbers=named)}"


def was_told(calls: Sequence[CallRecord], text: str) -> bool:
    """Say whether a result of this run held the text."""
    return any(text in result_text(call) for call in calls)


def result_text(call: CallRecord) -> str:
    """Give what the result of a call says, or nothing while it has none."""
    return shown_words({"text": call.result})


def was_read_again(calls: Sequence[CallRecord], artifact_id: str) -> bool:
    """Say whether this run was already asked for a second reading of the artifact."""
    return any(
        _READ_AGAIN in said and artifact_id in said
        for said in (result_text(call) for call in calls)
    )


def not_checked_text(kind: str) -> str:
    """Say that the check for mistakes could not be made."""
    return _NOT_CHECKED.format(kind=kind)


def rounds_told(calls: Sequence[CallRecord], artifact_id: str) -> int:
    """Count the saves of an artifact in this run that were told of faults."""
    return sum(
        _FAULTS in said and artifact_id in said
        for said in (result_text(call) for call in calls)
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
    there: list[str] = []
    told: set[str] = set()
    for part in at.parts:
        # What stands under a part that is told, such as the texts of a new slide,
        # is no change of its own. A part comes before those under it.
        if part.parent in told:
            told.add(part.part_id)
        elif part.part_id in wanted:
            there.append(part.part_id)
            told.add(part.part_id)
    if not there:
        return ""
    label = " ".join(form.label(at, there[0]).split())
    # The store refuses a line with a character that turns text or can't be
    # seen, and a change must not fail for one in the text it is about.
    label = "".join(filter(is_one_line, label))
    # The store takes a line of 256, and a list shows far less of it.
    line = label if len(label) <= 80 else label[:79] + "…"
    return line if len(there) == 1 else f"{line} and {len(there) - 1} more"
