"""The question a job's run ends with when it found other than what you wrote. Pure.

Code asks it, since a model forgets to, or asks about the same thing each morning.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass

from lamplighter.core.disagreement import Disagreement
from lamplighter.core.job_ending import JobQuestion
from lamplighter.ports import AskedAbout

# One question holds as many as can be read at a glance. The rest wait for the next
# run, which finds them again.
MOST_AT_ONCE = 5
# How many a job remembers having asked about, the newest.
MOST_REMEMBERED = 200
_ONE = "{row}: you wrote {yours} under {column}, and this run found {found}. Change it?"
_ONE_EMPTIED = "{row}: you emptied {column}, and this run found {found}. Change it?"
_SEVERAL = "This run found something else than what you wrote: {each}. Change them?"
_IN_A_LIST = "{row}, {column}: {found}, where you have {yours}"
_CHANGE_ONE = "Change it to {found}"
_KEEP_ONE = "Keep it as it is"
_CHANGE_ALL = "Change them all"
_KEEP_ALL = "Keep them as they are"


@dataclass(frozen=True, slots=True)
class AskedAtTheEnd:
    """What a job's run asks you at its end, and which of your cells that is about."""

    question: JobQuestion | None = None
    about: tuple[AskedAbout, ...] = ()


def asked_at_the_end(
    said: JobQuestion | None,
    found: Sequence[Disagreement],
    before: Sequence[AskedAbout],
) -> AskedAtTheEnd:
    """Give the one question of a run: the model's own, or the one about your cells.

    `before` are the cells the job asked about already. A run asks one thing, so what
    the model asks about something else comes first, and the next run finds the rest
    again. A row that its question names is asked about by that.
    """
    new = to_ask(found, before)
    if said is not None:
        named = tuple(each.about for each in new if _names(said.text, each.row))
        return AskedAtTheEnd(said, named)
    if not new:
        return AskedAtTheEnd()
    return AskedAtTheEnd(question_on(new), tuple(each.about for each in new))


def _names(text: str, row: str) -> bool:
    # As a word of its own: a row called "Al" isn't named by "also".
    name = rf"(?<!\w){re.escape(row.casefold())}(?!\w)"
    return re.search(name, text.casefold()) is not None


def to_ask(
    found: Sequence[Disagreement], asked: Sequence[AskedAbout]
) -> tuple[Disagreement, ...]:
    """Give those to ask about now: each once for what was found, and not too many.

    Of two values a run found for one cell, the last one counts.
    """
    newest = {(each.about.row, each.about.column): each for each in found}
    new = [each for each in newest.values() if each.about not in asked]
    return tuple(new[:MOST_AT_ONCE])


def remembered(
    before: Sequence[AskedAbout], now: Sequence[AskedAbout]
) -> tuple[AskedAbout, ...]:
    """Give all a job has asked about, without the oldest of too many."""
    return (*before, *now)[-MOST_REMEMBERED:]


def question_on(asked: Sequence[Disagreement]) -> JobQuestion:
    """Give the one question that asks about all of these, which are at least one."""
    if len(asked) > 1:
        each = "; ".join(map(_in_a_list, asked))
        return JobQuestion(_SEVERAL.format(each=each), (_CHANGE_ALL, _KEEP_ALL))
    one, found = asked[0], asked[0].about.found
    words = _ONE_EMPTIED if one.yours is None else _ONE
    text = words.format(row=one.row, column=one.column, yours=one.yours, found=found)
    return JobQuestion(text, (_CHANGE_ONE.format(found=found), _KEEP_ONE))


def _in_a_list(one: Disagreement) -> str:
    yours = "nothing" if one.yours is None else one.yours
    return _IN_A_LIST.format(
        row=one.row, column=one.column, found=one.about.found, yours=yours
    )
