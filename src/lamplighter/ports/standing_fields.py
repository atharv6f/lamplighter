"""Where a job stands as JSON: how it is written, and the one reader that checks it."""

from dataclasses import replace

from lamplighter.ports.job_starts import is_date
from lamplighter.ports.json_text import read_saved_json, saved_json
from lamplighter.ports.plain import from_stored
from lamplighter.ports.scheduled_job import NextStep, Standing
from lamplighter.ports.value_rules import is_id, is_time_text

MOST_HEADLINE_CHARS = 80
MOST_LINE_CHARS = 240
MOST_NEXT = 5
MOST_NEXT_CHARS = 120
# What a job says of itself when its run gave no headline that can be shown.
NO_HEADLINE = "The job ran."


def standing_json(standing: Standing) -> str:
    """Give where a job stands as the JSON text it is saved as."""
    return saved_json(standing)


def standing_from_json(text: str) -> Standing:
    """Give it back from its saved text. Raises ValueError for any other text."""
    standing = from_stored(Standing, read_saved_json(text))
    problem = standing_problem(standing)
    if problem is not None:
        raise ValueError(problem)
    return standing


def standing_problem(standing: Standing) -> str | None:
    """Say what is wrong with where a job is said to stand, or None."""
    if not _fits(standing.headline, 1, MOST_HEADLINE_CHARS):
        return f"The headline must be 1 to {MOST_HEADLINE_CHARS} characters on a line."
    if not _fits(standing.line, 0, MOST_LINE_CHARS):
        return f"The line must be at most {MOST_LINE_CHARS} characters."
    if len(standing.next) > MOST_NEXT or not all(map(_is_step, standing.next)):
        return (
            f"What comes next must be at most {MOST_NEXT} things, each 1 to"
            f" {MOST_NEXT_CHARS} characters on a line, with a date or none."
        )
    writers = (standing.session_id, standing.line_from, standing.next_from)
    named = all(is_id(writer) for writer in writers if writer is not None)
    if not is_time_text(standing.due_at) or not named:
        return "Where a job stands names the run that wrote it and when it was due."
    return None


def fitting_standing(standing: Standing) -> Standing:
    """Give where a job stands with its texts made to fit the rules above.

    A model wrote them, and may have copied a mail's subject with a hidden
    character in it. What can't be printed goes, a long text is cut at a word,
    and a step with no text left goes. A date that is none goes, and its text
    stays.
    """
    steps = [
        replace(
            step,
            text=_fitting(step.text, MOST_NEXT_CHARS),
            date=step.date if is_date(step.date) else None,
        )
        for step in standing.next
    ]
    return replace(
        standing,
        headline=_fitting(standing.headline, MOST_HEADLINE_CHARS) or NO_HEADLINE,
        line=_fitting(standing.line, MOST_LINE_CHARS),
        next=tuple(step for step in steps if step.text)[:MOST_NEXT],
    )


def without_words_of(standing: Standing, session_id: str) -> Standing | None:
    """Give where a job stands without what a session's run wrote, or None.

    None when nothing is left of it.
    """
    writer = standing.session_id
    line = "" if (standing.line_from or writer) == session_id else standing.line
    following = () if (standing.next_from or writer) == session_id else standing.next
    if writer != session_id:
        return replace(standing, line=line, next=following)
    if not line and not following:
        return None
    return replace(standing, headline=NO_HEADLINE, line=line, next=following)


def _fitting(text: str, most: int) -> str:
    spaced = " ".join(text.split())
    line = "".join(c for c in spaced if c.isprintable()).strip()
    if len(line) <= most:
        return line
    # One character is left for the mark that says it was cut.
    words, _, _ = line[:most].rpartition(" ")
    return f"{(words or line)[: most - 1]}…"


def _is_step(step: NextStep) -> bool:
    return _fits(step.text, 1, MOST_NEXT_CHARS) and (
        step.date is None or is_date(step.date)
    )


def _fits(text: str, least: int, most: int) -> bool:
    return least <= len(text) <= most and (text == "" or text.isprintable())
