"""What a job was told, a line for each time: its brief, and what you said since. Pure.

The first line is the brief. Each line after it is one thing that holds from then
on, so each can be taken back by itself.
"""

from collections.abc import Sequence

from lamplighter.ports import ScheduledJob, ToldLine

IS_THE_BRIEF = (
    "That is its brief, and a job can't be without one. Give the whole new brief"
    " instead."
)
NO_SUCH_LINE = "It was told nothing of the kind since. It was told: {lines}"
NOTHING_SINCE = (
    "It was told nothing since its brief, so there is no such line. Give the whole"
    " new brief instead."
)


def with_brief(told: Sequence[ToldLine], new: ToldLine) -> tuple[ToldLine, ...]:
    """Give the lines with `new` in place of all their text, each kept where it can be.

    `new` holds the whole text a job is to have. The lines at its end that are still
    there word for word stay lines of their own, so a new brief doesn't make one
    text of everything you said since.
    """
    text, kept = new.text.strip(), list[ToldLine]()
    for line in reversed(told[1:]):
        start = text.removesuffix(f"\n{line.text}")
        if start == text or not start.strip():
            # Taken out of the text, or the only words that are left of it.
            continue
        text = start.rstrip()
        kept.insert(0, line)
    same = bool(told) and told[0].text == text
    first = told[0] if same else ToldLine(text, new.chat, new.message)
    return (first, *kept)


def with_line(told: Sequence[ToldLine], new: ToldLine) -> tuple[ToldLine, ...]:
    """Give the lines with one more, which is written on one line.

    One that says the same as a line there is not added again.
    """
    line = ToldLine(_one_line(new.text), new.chat, new.message)
    if any(_same(each.text, line.text) for each in told):
        return tuple(told)
    return (*told, line)


def without_line(told: Sequence[ToldLine], text: str) -> tuple[ToldLine, ...] | str:
    """Give the lines without the one that says `text`, or why it can't go."""
    since = told[1:]
    place = next((n for n, each in enumerate(since) if _same(each.text, text)), None)
    if place is not None:
        return without_place(told, place + 1)
    if _same(told[0].text, text):
        return IS_THE_BRIEF
    if not since:
        return NOTHING_SINCE
    return NO_SUCH_LINE.format(lines=" / ".join(each.text for each in since))


def without_place(told: Sequence[ToldLine], place: int) -> tuple[ToldLine, ...]:
    """Give the lines without the one at `place`, counted from 0 for the brief."""
    return (*told[:place], *told[place + 1 :])


def told_since(job: ScheduledJob) -> tuple[ToldLine, ...]:
    """Give what you told the job after its brief, oldest first."""
    return job.told[1:]


def _same(one: str, other: str) -> bool:
    # A model that gives a line back may change a capital or the last full stop.
    return _bare(one) == _bare(other)


def _bare(text: str) -> str:
    return _one_line(text).rstrip(".").casefold()


def _one_line(text: str) -> str:
    return " ".join(text.split())
