"""What a chat or a job is called when its use is told, and who may be told it."""

from collections.abc import Mapping
from dataclasses import dataclass

from lamplighter.core.link.use_tally import Place, UseTally
from lamplighter.ports import Asker, ThingName, may_know

# What stands for those that have no name to give. Nothing says why.
OTHER_CHATS = "Other chats"
OTHER_JOBS = "Other jobs"
DELETED_JOBS = "Deleted jobs"
DELETED_CHATS = "Deleted chats and comments"
COMMENTS = "Comments on artifacts"
OTHER_WORK = "Other work"
_NO_TITLE = "A chat with no name"


@dataclass(frozen=True, slots=True)
class JobFacts:
    """What a job is called now, and the marks that say who may be told."""

    name: str
    kept_here: bool
    outside: bool


@dataclass(frozen=True, slots=True)
class Told:
    """What somebody is told of a chat or a job.

    `name` is None when they are not told which it is: `label` then stands for
    all of those together. `folder` is the name of the chat's folder.
    """

    label: str
    name: ThingName | None = None
    folder: str | None = None
    outside: bool = False


@dataclass(frozen=True, slots=True)
class UseNames:
    """The names of jobs and folders now, each by its id, and who asks for them."""

    jobs: Mapping[str, JobFacts]
    folders: Mapping[str, str]
    asker: Asker

    def told(self, place: Place, tally: UseTally) -> Told:
        """Give what the asker is told of a place. This alone decides it."""
        match place.kind:
            case "chat":
                return self._chat(place.id, tally)
            case "job":
                return self._job(place.id)
            case "comment":
                return Told(COMMENTS)
            case "deleted":
                return Told(DELETED_CHATS)
            case "other":
                return Told(OTHER_WORK)

    def _chat(self, session_id: str, tally: UseTally) -> Told:
        chat = tally.chat(session_id)
        if chat is None or not may_know(self.asker, chat.kept_here):
            return Told(OTHER_CHATS)
        return Told(
            label=chat.title or _NO_TITLE,
            name=ThingName("chat", session_id),
            folder=None if chat.folder is None else self.folders.get(chat.folder),
            outside=chat.outside,
        )

    def _job(self, job_id: str) -> Told:
        job = self.jobs.get(job_id)
        if job is None:
            return Told(DELETED_JOBS)
        if not may_know(self.asker, job.kept_here):
            return Told(OTHER_JOBS)
        return Told(job.name, ThingName("job", job_id), outside=job.outside)
