"""A desk for comments, with a made-up type of artifact and a scripted model."""

import asyncio
import dataclasses
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path

from lamplighter.adapters import FakeWordReader, FakeWorkbookReader, ScriptedReply
from lamplighter.app.link.live_thinking import LiveComments
from lamplighter.core.artifact_parts import ArtifactParts
from lamplighter.core.comment_desk import CommentDesk, CommentParts
from lamplighter.core.right_of_way import RightOfWay
from lamplighter.core.run_configs import TurnParts
from lamplighter.core.run_spec import RunSpec
from lamplighter.ports import (
    LAST,
    AddPart,
    ArtifactAt,
    ArtifactComment,
    ArtifactEdit,
    ArtifactPart,
    ArtifactType,
    Event,
    Failure,
    JsonObject,
    Message,
    ModelRequest,
    NewComment,
    NewPartId,
    Place,
    ReasoningPart,
    TakeOutPart,
    TextPart,
    ToolCallPart,
    ToolResultPart,
    Unreadable,
    WritePart,
    comment_session_id,
)
from lamplighter.ports.owner_records import CommentWork
from tests.artifact_kit import ARTIFACT, YOU, World, open_world
from tests.loop_kit import Loop, in_memory
from tests.model_by_request import ModelByRequest
from tests.model_samples import USAGE
from tests.run_history import SPEC
from tests.sheet_kit import NO_EXCEL
from tests.waiting_clock import JumpingClock

CHAT = "s-lunch"
FROM_THE_HARNESS = "Note from the harness"
UNREADABLE = "<not a paragraph>"
FAULTY = "a dead link"


@dataclass(frozen=True)
class PlainForm:
    """Paragraphs with an empty line between them. Satisfies ArtifactForm.

    A part's scope is the part and all that is under it, so one with others
    under it stands for a heading and its section.
    """

    type: ArtifactType = "document"
    how_to: str = "Leave an empty line between paragraphs."

    def read(
        self, text: str, new_id: NewPartId, others: Sequence[ArtifactPart] = ()
    ) -> tuple[AddPart, ...] | Unreadable:
        if UNREADABLE in text:
            return Unreadable(("A paragraph can't look like a tag.",))
        return tuple(
            AddPart(new_id(), "text", None, LAST, {"md": each}, each)
            for each in _paragraphs(text)
        )

    def blank(self, new_id: NewPartId) -> tuple[AddPart, ...]:
        return (AddPart(new_id(), "text", None, LAST, {"md": ""}),)

    def words(self, part: ArtifactPart) -> str:
        return str(part.body["md"])

    def scope(self, at: ArtifactAt, part_id: str | None) -> tuple[str, ...]:
        found: set[str | None] = {part_id}
        ids: list[str] = []
        for part in at.parts:
            if part_id is None or part.part_id == part_id or part.parent in found:
                found.add(part.part_id)
                ids.append(part.part_id)
        return tuple(ids)

    def called(self, at: ArtifactAt, name: str) -> tuple[str, ...]:
        return ()

    def carried(self, at: ArtifactAt, part_id: str) -> tuple[str, ...]:
        return self.scope(at, part_id)

    def arranged(
        self,
        at: ArtifactAt,
        part: ArtifactPart,
        asked: JsonObject,
        new_id: NewPartId,
    ) -> tuple[ArtifactEdit, ...] | None:
        return None

    def written(self, at: ArtifactAt, scope: Sequence[str]) -> str:
        return "\n\n".join(str(p.body["md"]) for p in at.parts if p.part_id in scope)

    async def shown(self, at: ArtifactAt, part_id: str | None) -> str | Failure:
        return self.written(at, self.scope(at, part_id))

    async def rewrite(
        self, at: ArtifactAt, scope: Sequence[str], text: str, new_id: NewPartId
    ) -> tuple[ArtifactEdit, ...] | Unreadable | Failure:
        drafts = self.read(text, new_id)
        if isinstance(drafts, Unreadable):
            return drafts
        parts = [part for part in at.parts if part.part_id in scope]
        edits: list[ArtifactEdit] = []
        for part, draft in zip(parts, drafts, strict=False):
            if part.body != draft.body:
                edits.append(
                    WritePart(part.part_id, at.version, draft.body, draft.words)
                )
        edits += [TakeOutPart(p.part_id, at.version) for p in parts[len(drafts) :]]
        after = parts[-1].part_id
        for draft in drafts[len(parts) :]:
            parent = parts[-1].parent
            edits.append(dataclasses.replace(draft, parent=parent, after=after))
            after = draft.part_id
        return tuple(edits)

    async def insert(
        self, at: ArtifactAt, place: Place, text: str, new_id: NewPartId
    ) -> tuple[ArtifactEdit, ...] | Unreadable | Failure:
        raise AssertionError("a comment inserts nothing")

    async def results(self, at: ArtifactAt) -> tuple[str, ...]:
        """Give nothing: these texts work nothing out."""
        del at
        return ()

    def word(self, at: ArtifactAt, part: ArtifactPart) -> str:
        return "paragraph"

    def label(self, at: ArtifactAt, part_id: str) -> str:
        part = next(p for p in at.parts if p.part_id == part_id)
        over = [p for p in at.parts if p.part_id == part.parent]
        return str((over or [part])[0].body["md"])

    async def faults(self, at: ArtifactAt) -> tuple[str, ...] | Failure:
        return tuple(
            f"{part.part_id}: this has {FAULTY}."
            for part in at.parts
            if FAULTY in str(part.body["md"])
        )


def _paragraphs(text: str) -> list[str]:
    return [each.strip() for each in text.split("\n\n") if each.strip()]


@dataclass(frozen=True)
class Does:
    """What the made-up helper does with a comment: a new text, or only words.

    `new` is given the message, so it can build on the text it was shown.
    `first_says` is what it writes in place of making its change, until it is told
    that nothing is changed. `thinks` is what it thinks before each step.
    """

    says: str
    new: Callable[[str], str] | None = None
    first_says: str | None = None
    thinks: ReasoningPart | None = None


def newest_message(messages: Sequence[Message]) -> str:
    """Give the newest message of yours to the helper, whole."""
    for message in reversed(messages):
        for part in message.parts:
            if message.role != "user" or not isinstance(part, TextPart):
                continue
            if not part.text.startswith(FROM_THE_HARNESS):
                return part.text
    raise AssertionError("a request has a message")


def part_shown(message: str) -> str:
    """Give the commented part as a message shows it."""
    after = message.split("The comment is on this part of it", 1)[1]
    text = after.split(":\n\n", 1)[1]
    for end in ("\n\nTheir comment:", "\n\nTheir reply", "\n\nThe part was changed"):
        text = text.split(end, 1)[0]
    return text


def helper_model(does: Mapping[str, Does]) -> Callable[[ModelRequest], ScriptedReply]:
    """Play what `does` says for the comment a message ends with.

    A call whose result was lost in two kills comes back as an error, and is
    then made again, as a real helper is told to.
    """

    def choose(request: ModelRequest) -> ScriptedReply:
        message = newest_message(request.messages)
        doing = does[message.rsplit("\n", 1)[1]]
        thought = () if doing.thinks is None else (doing.thinks,)
        last = request.messages[-1].parts[-1]
        kept = isinstance(last, ToolResultPart) and not last.is_error
        told = isinstance(last, TextPart) and last.text.startswith(FROM_THE_HARNESS)
        if doing.first_says is not None and not told and not kept:
            return ScriptedReply(
                (*thought, TextPart(text=doing.first_says)), "end", USAGE
            )
        if doing.new is None or kept:
            return ScriptedReply((*thought, TextPart(text=doing.says)), "end", USAGE)
        text = doing.new(message)
        call = ToolCallPart(id="call_a", name="change", arguments={"text": text})
        return ScriptedReply((*thought, call), "tool_calls", USAGE)

    return choose


@dataclass
class Desk:
    """A desk over real stores for the artifact and made-up ones for the rest."""

    world: World
    loop: Loop
    model: ModelByRequest
    spec: RunSpec = SPEC
    paused: bool = False
    changed: int = 0
    kept_spec: list[bool] = field(default_factory=list[bool])
    refused: Failure | None = None

    def __post_init__(self) -> None:
        self.desk: CommentDesk | None = None
        # Each state of the work on the comments, as the app is told of it.
        self.told: list[dict[str, CommentWork]] = []
        self.live = LiveComments(lambda: self.told.append(dict(self.live.now())))
        self.way = RightOfWay(self._freed, lambda: self.paused)

    def _freed(self) -> None:
        if self.desk is not None:
            self.desk.wake.wake()

    def made(self) -> CommentDesk:
        """Give a new desk on the same stores, as after a restart."""

        async def run_parts(
            events: Sequence[Event], kept_here: bool
        ) -> TurnParts | Failure:
            del events
            self.kept_spec.append(kept_here)
            if self.refused is not None:
                return self.refused
            spec = dataclasses.replace(self.spec, kept_here=kept_here)
            return TurnParts(spec, self.loop.deps, None)

        def changed() -> None:
            self.changed += 1

        self.desk = CommentDesk(
            CommentParts(
                deps=self.loop.deps,
                run_parts=run_parts,
                artifacts=ArtifactParts(
                    self.world.store,
                    self.world.library,
                    self.world.comments,
                    {"document": PlainForm()},
                    FakeWorkbookReader(),
                    FakeWordReader(),
                    NO_EXCEL,
                ),
                way=self.way,
                changed=changed,
                watch=self.live.watch,
                unwatch=self.live.ended,
            )
        )
        return self.desk

    async def add(
        self, number: int, text: str, part_id: str | None, chat: str | None = CHAT
    ) -> str:
        """Save a comment of yours. Later ones are written later."""
        comment_id = f"c-{number:012x}"
        self.world.clock.wall += timedelta(seconds=1)
        added = await self.world.comments.add(
            NewComment(
                comment_id=comment_id,
                artifact_id=ARTIFACT,
                part_id=part_id,
                at_version=1,
                marked=None,
                session_id=chat,
                written_in_chat=True,
                text=text,
                by=YOU,
                asker="you",
                outside=False,
            )
        )
        assert added is None, added
        return comment_id

    async def comment(self, comment_id: str) -> ArtifactComment:
        found = await self.world.comments.get(comment_id)
        assert isinstance(found, ArtifactComment), found
        return found

    async def waiting(self) -> int:
        found = await self.world.comments.waiting()
        assert not isinstance(found, Failure), found
        return len(found)

    async def texts(self) -> list[str]:
        at = await self.world.library.get(ARTIFACT)
        assert isinstance(at, ArtifactAt), at
        return [str(part.body["md"]) for part in at.parts]

    async def helper(self, comment_id: str) -> tuple[Event, ...]:
        return await self.loop.events(comment_session_id(comment_id))

    async def until(self, done: Callable[[], Awaitable[bool]]) -> None:
        """Run a new desk until `done`, then stop it as the service's end does."""
        running = asyncio.ensure_future(self.made().run())
        try:
            for _ in range(20_000):
                if await done():
                    return
                if running.done():
                    raise AssertionError(running.result())
                await asyncio.sleep(0)
            raise AssertionError("the desk never got there")
        finally:
            running.cancel()
            await asyncio.wait([running])

    async def until_answered(self) -> None:
        """Run a new desk until every comment has an answer."""

        async def answered() -> bool:
            return await self.waiting() == 0

        await self.until(answered)


def desk(
    folder: Path,
    parts: Sequence[AddPart],
    does: Mapping[str, Does],
    seconds: float = 0.0,
    spec: RunSpec = SPEC,
) -> Desk:
    """Give a desk on one artifact, whose helpers take `seconds` for each reply."""
    clock = JumpingClock()
    model = ModelByRequest(helper_model(does), clock, seconds)
    world = open_world(folder)
    world.make(*parts)
    return Desk(world, in_memory(model, clock), model, spec)
