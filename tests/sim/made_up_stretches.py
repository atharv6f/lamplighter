"""Made-up stretches for tests: short, with one thing each to look at."""

import os
import tempfile
from pathlib import Path

from lamplighter.ports import JsonObject
from tests.sim.stretch import Answer, Call, Message, Place, Stretch, StretchJob, Turn

HOUR_S = 3600.0


def new_root() -> Path:
    """Give a new empty folder for a stretch's store."""
    # In memory where the system has a folder there: the service syncs its
    # heartbeat file at each tick, every 15 seconds, and on a disk those
    # syncs took a third of a stretch's time.
    shm = Path("/dev/shm")
    folder = tempfile.mkdtemp(prefix="ll", dir=shm if shm.is_dir() else None)
    # Resolved, since the service refuses a tool folder reached through a
    # link, and on a Mac the system's temporary folder is under /var, which
    # is a link to /private/var.
    return Path(os.path.realpath(folder))


def asking(
    answers: list[tuple[Place, str, Answer]], jobs: tuple[StretchJob, ...] = ()
) -> Stretch:
    """Give a stretch of your messages, each with one call asked about and your answer.

    One message every two hours, then the last word at each place, and
    each job's turn with no call.
    """
    messages: list[Message] = []
    turns: list[Turn] = []
    for number, (place, tool, answer) in enumerate(answers, start=1):
        tag = f"m{number}"
        text = f"[{tag}] A made-up message, number {number}."
        messages.append(Message(place, number * 2 * HOUR_S, "say", text))
        call = Call(f"call-{number}", tool, _arguments(tool, number), answer)
        turns.append(Turn(tag, ((call,),), f"[{tag}] A made-up answer."))
    end = (len(answers) + 2) * 2 * HOUR_S
    used = {place for place, _, _ in answers}
    places: list[Place] = (
        ["telegram", "terminal"] if "terminal" in used else ["telegram"]
    )
    barrier = tuple(
        Message(place, end, "say", f"[last-{place}] A made-up last word.")
        for place in places
    )
    turns += [Turn(f"last-{p}", (), f"[last-{p}] A made-up answer.") for p in places]
    turns += [Turn(job.job_id, (), f"[{job.job_id}] A made-up answer.") for job in jobs]
    return Stretch(
        seed=1,
        days=0,
        zone="Pacific/Auckland",
        terminal_chats="terminal" in places,
        messages=tuple(messages),
        jobs=jobs,
        turns=tuple(turns),
        barrier=barrier,
    )


def _arguments(tool: str, number: int) -> JsonObject:
    arguments: dict[str, JsonObject] = {
        "book": {"slot": f"slot-{number}"},
        "launch": {"what": f"thing-{number}"},
        "post": {"to": f"friend-{number}", "text": f"Made-up post {number}."},
    }
    return arguments[tool]
