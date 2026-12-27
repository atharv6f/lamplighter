"""Works out where a chat's traces are filed: its title and its folder.

Both are read from the log, and each change of them has an event there. So
the projector learns of every change by reading on, and never has to
compare a chat with what the trace store shows.
"""

import re
from collections.abc import Sequence
from datetime import datetime

from lamplighter.core.link.project_session import title_of
from lamplighter.core.link.projector import fold
from lamplighter.core.link.session_fold import Outside, SessionFold, new_fold
from lamplighter.core.session_roots import SessionRoots
from lamplighter.ports import (
    USER_MESSAGE,
    Event,
    EventLog,
    Failure,
    FolderStore,
    TracePlace,
    name_from_id,
    side_log_id,
)

# The folder of a chat you filed in none, and of a job's run you filed in none.
CHATS = "Chats"
JOBS = "Jobs"
# The title of a chat with no name whose first message has no words to show.
NO_WORDS = "Chat"

# The time a message was told to the model with: "Thursday 24 December 2026, ...".
_TOLD_DAY = re.compile(r"\w+ (\d{1,2} \w+ \d{4}), ")


class TracePlaces:
    """Gives the place of a chat now. Each chat's first message is read once."""

    __slots__ = ("_folders", "_log", "_openings", "_roots")

    def __init__(self, log: EventLog, folders: FolderStore) -> None:
        """Read chats from `log`, and the names of folders from `folders`."""
        self._log = log
        self._folders = folders
        self._roots = SessionRoots(log)
        self._openings: dict[str, tuple[Event, ...]] = {}

    async def chat_of(self, session_id: str) -> str | Failure:
        """Give the chat a session is part of: a helper's is the one it works for."""
        return await self._roots.root_of(session_id)

    async def place_of(self, chat_id: str) -> TracePlace | None | Failure:
        """Give the chat's place now, or None for a chat that is not in the log."""
        opening = await self._opening(chat_id)
        if isinstance(opening, Failure):
            return opening
        if not opening:
            return None
        side = await self._log.read(side_log_id(chat_id), 0)
        if isinstance(side, Failure):
            return side
        shown = _as_listed(chat_id, opening, side)
        job_id = _job_of(opening)
        folder = await self._folder_name(shown.filed)
        if isinstance(folder, Failure):
            return folder
        return TracePlace(
            chat_id=chat_id,
            title=_title(shown, opening, job_id),
            folder=folder or (CHATS if job_id is None else JOBS),
        )

    def chat_left(self, chat_id: str) -> None:
        """Drop what is kept of a chat that was deleted, so it has no place now."""
        self._openings.pop(chat_id, None)

    async def _opening(self, chat_id: str) -> tuple[Event, ...] | Failure:
        """Give the chat's events up to its first message, which never change."""
        if chat_id in self._openings:
            return self._openings[chat_id]
        events = await self._log.read(chat_id, 0)
        if isinstance(events, Failure):
            return events
        for count, event in enumerate(events, start=1):
            if event.type == USER_MESSAGE:
                self._openings[chat_id] = events[:count]
                return events[:count]
        return events

    async def _folder_name(self, folder_id: str | None) -> str | None | Failure:
        if folder_id is None:
            return None
        rows = await self._folders.all()
        if isinstance(rows, Failure):
            return rows
        return next((row.name for row in rows if row.folder_id == folder_id), None)


def _as_listed(
    chat_id: str, opening: Sequence[Event], side: Sequence[Event]
) -> SessionFold:
    """Give the chat as the app's list of chats shows it, so both say one title."""
    state = new_fold(chat_id, Outside())
    for event in sorted((*opening, *side), key=lambda event: event.pos):
        state = fold(state, event).fold
    return state


def _job_of(opening: Sequence[Event]) -> str | None:
    job_id = opening[-1].payload.get("job_id")
    return job_id if isinstance(job_id, str) else None


def _title(shown: SessionFold, opening: Sequence[Event], job_id: str | None) -> str:
    if shown.named:
        return shown.named
    if job_id is not None:
        # The first words of a job's run are its brief, the same every day.
        return f"{name_from_id(job_id)}, {_day_of(opening[-1])}"
    words = "" if shown.session is None else title_of(shown.session)
    return " ".join(words.split()) or NO_WORDS


def _day_of(message: Event) -> str:
    """Give the day a message was sent, where you were then: `Dec 24`."""
    told = message.payload.get("told_time")
    day = _TOLD_DAY.match(told) if isinstance(told, str) else None
    if day is None:
        sent = datetime.fromisoformat(message.at)
    else:
        sent = datetime.strptime(day.group(1), "%d %B %Y")
    return f"{sent:%b} {sent.day}"
