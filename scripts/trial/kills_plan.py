"""What the `kills` session does and when, drawn from its seed.

Over 100 minutes: a made-up chat line every 3 minutes; a `kill -9` in each
of four windows, at minutes 5, 20, 35 and 50 moved by up to one minute,
each 2 minutes long, at the first moment a run is open in it; then a
`launchctl kickstart -k` at minutes 75 and 90. Each window holds the start
of a line, one minute after its minute, so a run opens in it. The windows
keep every kill at least 12 minutes after the one before, and the service
empties its file of starts once it has been up 10 minutes, so safe mode
never trips.
"""

import random
from dataclasses import dataclass

from lamplighter.ports import Every, ScheduledJob, ToldLine

KILLS_AT_S = (300.0, 1200.0, 2100.0, 3000.0)
KILL_WINDOW_S = 120.0
# How far a window's start is moved, at most. A line starts at each kill's
# minute plus one, so no window starts after it.
MOVED_S = 60.0
KICKSTARTS_AT_S = (4500.0, 5400.0)
LINE_EVERY_S = 180.0
SESSION_S = 6000.0
# The trial's one job, every 5 minutes, that writes a line, as the soak's
# does, with its reply on Telegram. The brief names the file tools: a job
# that reaches for the shell waits hours for your yes, and the trial is never
# quiet. Asked for "the current time", the local model ran `date` and then
# the shell to add the line.
_BRIEF = (
    "Add one line to kills/log.txt in the work folder: the word kills, a"
    " space, then the due time as the line above gives it. Use only the file"
    " tools read_file, write_file and edit_file, never a shell command."
)
JOB = ScheduledJob(
    id="kills-line",
    name="Kills line",
    zone="UTC",
    starts=(Every(5),),
    told=(ToldLine(_BRIEF),),
    catch_up_hours=1,
)
# Each made-up line asks for a run of the local model: some with a tool
# call, so a kill can land between a call's intent and its result.
_ASKS = (
    "Add the line 'note {n}' to kills/notes.txt in the work folder, then say done.",
    "What is {n} times 7? Answer with the number only.",
    "Read kills/notes.txt in the work folder and say how many lines it has.",
    "Write one short sentence about the number {n}.",
)


@dataclass(frozen=True, slots=True)
class PlannedLine:
    """One made-up chat line: when it is due from the session's start, and its words."""

    at_s: float
    native_id: str
    text: str


@dataclass(frozen=True, slots=True)
class KillsPlan:
    """The session's plan: each kill's window, the kickstarts and the lines.

    Times are seconds from the session's start. A kill's window runs for 2
    minutes from its drawn moment. The kill lands at the first moment in it
    that a run is open, and at its end when none opens, which the session
    counts as broken.
    """

    seed: int
    kill_windows: tuple[tuple[float, float], ...]
    kickstarts_at_s: tuple[float, ...]
    lines: tuple[PlannedLine, ...]


def draw_kills(seed: int, stamp: str) -> KillsPlan:
    """Draw the plan of `seed`.

    `stamp` names the session's run, such as its UTC start, so a line id
    is new in the store whichever seed a run before it used.
    """
    drawn = random.Random(seed)
    starts = [at + drawn.uniform(0.0, MOVED_S) for at in KILLS_AT_S]
    kills = tuple((start, start + KILL_WINDOW_S) for start in starts)
    count = int(SESSION_S // LINE_EVERY_S)
    lines = tuple(
        PlannedLine(
            n * LINE_EVERY_S,
            f"kills-{stamp}-{n}",
            drawn.choice(_ASKS).format(n=n),
        )
        for n in range(count)
    )
    return KillsPlan(seed, kills, KICKSTARTS_AT_S, lines)
