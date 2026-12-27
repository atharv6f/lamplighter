"""Where a job stands as JSON: how it is written, and the one reader that checks it."""

from lamplighter.ports.job_starts import is_date
from lamplighter.ports.json_text import read_saved_json, saved_json
from lamplighter.ports.plain import from_stored
from lamplighter.ports.scheduled_job import NextStep, Standing
from lamplighter.ports.value_rules import is_id, is_time_text

MOST_HEADLINE_CHARS = 80
MOST_LINE_CHARS = 240
MOST_NEXT = 5
MOST_NEXT_CHARS = 120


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
    if not is_time_text(standing.due_at) or not is_id(standing.session_id):
        return "Where a job stands names the run that wrote it and when it was due."
    return None


def _is_step(step: NextStep) -> bool:
    return _fits(step.text, 1, MOST_NEXT_CHARS) and (
        step.date is None or is_date(step.date)
    )


def _fits(text: str, least: int, most: int) -> bool:
    return least <= len(text) <= most and (text == "" or text.isprintable())
