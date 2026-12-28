"""Finds a reason to offer something after a reply, with code only. Pure.

Most replies give none, so a model is asked about few of them. A reason is
only a first guess: a model then looks at it (see `offer_look.py`).
"""

import functools
import itertools
import re
from dataclasses import dataclass

from lamplighter.core.offer_moment import KnownJob, Moment, Reason, Typed

# What people call each account, by the name of its server.
_ACCOUNTS = {
    "gmail": r"\b(gmail|(e-?)?mails?|inbox)\b",
    "calendar": r"\bcalendars?\b",
    "notion": r"\bnotion\b",
    "slack": r"\bslack\b",
    "github": r"\bgithub\b",
}
# Words too common to say that two requests are about the same thing.
_COMMON = frozenset(
    re.findall(
        r"\w+",
        "a about again all am an and another any anything are as at be been by can"
        " could did do does for from get give had has have how i if in is it its like"
        " list me my new no not now of on one or our out please show so some tell than"
        " that the their them then there these they this to up us was we were what"
        " when which who why will with would yet you your",
    )
)
_ABOUT_THEM = re.compile(r"\b(i|i'm|i've|i'd|my|we|we're|our|us)\b", re.I)
_CHANGED = re.compile(r"\b(now|moved|switched|since|changed|no longer|anymore)\b", re.I)
# Said of today, so not a lasting fact about them.
_OF_TODAY = re.compile(
    r"\b(today|tonight|yesterday|tomorrow|this (morning|afternoon|evening|week))\b",
    re.I,
)
# Said of a piece of work that goes on or ends, so not of something to repeat.
_GOES_ON_OR_ENDS = re.compile(
    r"\b(again|still|yet|once more|one more|final|finally|"
    r"last(?! (night|week|month|year|[a-z]+day)))\b",
    re.I,
)
_CORRECTS = re.compile(
    r"\b(no|not|wrong|instead|again|too|rather|always|never|leave out|left out|"
    r"first|last time|next time|from now on|in future|missing|should)\b",
    re.I,
)
# Days of the same request, all the same day of the week, that make a habit.
# Five were tried in its place and told a habit apart no better.
_HABIT_DAYS = 3
# A saved fact is offered one by one, so a long list is cut to the likeliest.
_MOST_STALE_FACTS = 10


@dataclass(frozen=True, slots=True)
class WeeklyHabit:
    """The same request on one day of the week, `times` weeks. The newest three."""

    weekday: str
    times: int
    requests: tuple[str, ...]


def reasons_of(moment: Moment) -> tuple[Reason, ...]:
    """Give everything that may be offered after this reply. Usually nothing."""
    found = (
        *_accounts(moment),
        *_job_and_skill_in_use(moment),
        *_facts(moment),
        *_repeats(moment),
        *_pages(moment),
        *_ways_of_working(moment),
    )
    return tuple(reason for reason in found if reason.kind not in moment.done)


def sentences(text: str) -> list[str]:
    """Split a text at each end of a sentence and each new line."""
    parts = re.split(r"(?<=[.?!])\s+|\s*\n\s*", text)
    return [part for part in parts if part.strip()]


def same_requests(moment: Moment) -> list[Typed]:
    """Give what they typed on earlier days that asks for the same as this chat."""
    return [typed for typed in moment.past if similar(typed.text, moment.said[0])]


def similar(one: str, other: str) -> bool:
    """Say whether two requests share two words, and half of the shorter one's."""
    a, b = _words(one), _words(other)
    both = len(a & b)
    return both >= 2 and both >= 0.5 * min(len(a), len(b))


@functools.lru_cache(maxsize=10_000)
def _words(text: str) -> frozenset[str]:
    """Give the words that say what a text is about, without their endings.

    A message is compared with each request that comes after it, so its
    words are worked out once and kept.
    """
    found = re.findall(r"[a-z0-9]+", text.lower().replace("'s", ""))
    return frozenset(
        re.sub(r"(ing|ed|es|s)$", "", word) or word
        for word in found
        if word not in _COMMON
    )


def _accounts(moment: Moment) -> list[Reason]:
    """Give each account they named that isn't connected."""
    return [
        Reason("connect", f"Connect {name}", name)
        for name, named in _ACCOUNTS.items()
        if name not in moment.connected
        and any(re.search(named, said, re.I) for said in moment.said)
    ]


def _job_and_skill_in_use(moment: Moment) -> list[Reason]:
    """Give the changes of the job the chat is about, and of the skill it used."""
    found: list[Reason] = []
    if job_in_use(moment) is not None:
        name = moment.job or ""
        found.append(Reason("change_job", f"Change the job '{name}' from now on", name))
        found.append(Reason("check", f"Check every result of the job '{name}'", name))
    # With one message the skill has only just answered, so nothing says how
    # they liked it.
    if moment.skill is not None and len(moment.said) > 1:
        text = f"Change the skill '{moment.skill}' from now on"
        found.append(Reason("change_skill", text, moment.skill))
    return found


def job_in_use(moment: Moment) -> KnownJob | None:
    """Give the job the chat is about, or None with none or one since removed."""
    return next((job for job in moment.jobs if job.name == moment.job), None)


def _facts(moment: Moment) -> list[Reason]:
    """Give a new fact they told about themselves, and the saved ones it may replace."""
    told = [s for text in moment.said for s in sentences(text) if _is_lasting(s)]
    if not told:
        return []
    their_words = [_words(sentence) for sentence in told]
    shared = [f for f in moment.facts if any(_words(f) & w for w in their_words)]
    stale = shared
    if any(_CHANGED.search(sentence) for sentence in told):
        # A change can make a fact untrue that shares no word with it.
        stale = [*shared, *(f for f in moment.facts if f not in shared)]
    return [
        Reason("remember", "Remember a fact they told"),
        *(
            Reason("replace_fact", f"Replace the saved fact '{fact}'", fact)
            for fact in stale[:_MOST_STALE_FACTS]
        ),
    ]


def _is_lasting(sentence: str) -> bool:
    return (
        _ABOUT_THEM.search(sentence) is not None
        and _OF_TODAY.search(sentence) is None
        and not sentence.endswith("?")
    )


def weekly_habit(moment: Moment) -> WeeklyHabit | None:
    """Give the request they made on the same day of three weeks, when no job does it.

    Days in a row are no habit: a piece of work that ends can look the same.
    """
    if any(_GOES_ON_OR_ENDS.search(said) for said in moment.said):
        return None
    request = moment.said[0]
    if any(similar(f"{job.name} {job.brief}", request) for job in moment.jobs):
        return None
    # The last of each day, so a day they asked twice counts once.
    asked = {typed.day: typed.text for typed in same_requests(moment)}
    asked[moment.day] = request
    alike = list(
        itertools.takewhile(
            lambda day: day.weekday() == moment.day.weekday(),
            sorted(asked, reverse=True),
        )
    )
    if len(alike) < _HABIT_DAYS:
        return None
    newest = tuple(asked[day] for day in reversed(alike[:_HABIT_DAYS]))
    return WeeklyHabit(f"{moment.day:%A}", len(alike), newest)


def _repeats(moment: Moment) -> list[Reason]:
    habit = weekly_habit(moment)
    if habit is None:
        return []
    return [Reason("repeat", f"Do this every {habit.weekday}", moment.said[0])]


def _pages(moment: Moment) -> list[Reason]:
    """Give each page of this chat that was opened on two earlier days too."""
    return [
        Reason("watch", f"Tell them when {page} changes", page)
        for page in moment.pages
        if len({typed.day for typed in moment.past if page in typed.pages}) >= 2
    ]


def _ways_of_working(moment: Moment) -> list[Reason]:
    """Give the same kind of work, corrected in this chat and on an earlier day."""
    if moment.skill is not None or moment.job is not None:
        return []
    if not any(_CORRECTS.search(said) for said in moment.said[1:]):
        return []
    days = {typed.day for typed in same_requests(moment)}
    if not any(t.day in days and _CORRECTS.search(t.text) for t in moment.past):
        return []
    request = moment.said[0]
    one_line = " ".join(request.split())
    text = f"Save how they want this done as a skill: '{one_line}'"
    return [Reason("skill", text, request)]
