"""The form of a whiteboard: how a model writes, reads and changes one."""

import json
import re
from collections.abc import Sequence
from dataclasses import replace

from lamplighter.adapters.board_text import (
    LONGEST_TEXT,
    Board,
    board_text,
    free_key,
    pieces_in,
    quoted,
    read_added,
    read_board,
    too_full,
    without_words,
)
from lamplighter.adapters.whiteboards.board_by_hand import by_hand_edits, near
from lamplighter.adapters.whiteboards.board_changes import board_edits, typed_edits
from lamplighter.adapters.whiteboards.board_parts import (
    ARROW,
    BOARD,
    DRAWING,
    GROUP,
    KeptBoard,
    board_drafts,
    kept_board,
    root_draft,
)
from lamplighter.adapters.whiteboards.board_words import pieces_in_words
from lamplighter.ports import (
    LAST,
    AddPart,
    ArtifactAt,
    ArtifactEdit,
    ArtifactPart,
    ArtifactType,
    JsonObject,
    JsonValue,
    NewPartId,
    Place,
    Unreadable,
    added,
)

HOW_TO = """\
A whiteboard is boxes and arrows. Write it as JSON only:
{"way": "down" or "right", "boxes": [{"id": "b1", "text": "...", "shape": "box", \
"question" or "note", "group": "..."}], "arrows": [{"from": "b1", "to": "b2", \
"text": "..."}]}
`way` is where the arrows mostly go: right for steps in time, down for who belongs \
under what.
A box holds a few words, at most about ten. Leave `shape` out for a plain box. A box \
with the shape question is a yes or no question, and each arrow out of it says its \
answer. A question that isn't answered by yes or no, such as "How do we get more \
people?", is a plain box. A note is a remark beside the steps. It needs no arrow, \
and an arrow from a note to a box says what it is about.
`group` is a name over several boxes, for a board the person describes in parts, \
such as stages, teams or rooms. Leave it out of every other board. That a step names \
a person or a place makes no group.
An arrow's text is short, and left out where it says nothing new.
Never two boxes for one thing, and never a box or an arrow the person didn't speak \
of. Code places everything, so say nothing about positions.
The shapes oval, diamond and text, which is words with no box, are drawn by the \
person. Leave them as they are, and use them for a new box only when asked. `near` \
says what a loose box stands by, and `drawings` are lines the person drew, which stay \
by themselves. Leave both out when you write.
To change a board, give the whole board again with only the asked change made. Every \
box that stays keeps its id and its words. Where something new comes between two \
boxes, the arrow between them goes through it.
Example:
{"way": "right", "boxes": [{"id": "b1", "text": "Parcel comes in"}, {"id": "b2", \
"text": "Is it damaged?", "shape": "question"}, {"id": "b3", "text": "Send it \
back"}, {"id": "b4", "text": "Put it on the shelf"}], "arrows": [{"from": "b1", \
"to": "b2"}, {"from": "b2", "to": "b3", "text": "yes"}, {"from": "b2", "to": "b4", \
"text": "no"}]}"""


class WhiteboardForm:
    """`ArtifactForm` for a whiteboard, which is always written as a whole.

    What a change on one box asks for often needs an arrow or a box beside
    it, so the scope of every part is the whole board. Only what differs is
    saved, so two changes on different boxes still don't meet.
    """

    @property
    def type(self) -> ArtifactType:
        """Give the type."""
        return "whiteboard"

    @property
    def how_to(self) -> str:
        """Give the words on writing one."""
        return HOW_TO

    def read(
        self, text: str, new_id: NewPartId, others: Sequence[ArtifactPart] = ()
    ) -> tuple[AddPart, ...] | Unreadable:
        """Give the parts of a new board."""
        board = read_board(text)
        if isinstance(board, Unreadable):
            return board
        return added(board_drafts(board), None, LAST, new_id)

    def blank(self, new_id: NewPartId) -> tuple[AddPart, ...]:
        """Give a board with nothing on it."""
        return added((root_draft("right"),), None, LAST, new_id)

    def scope(self, at: ArtifactAt, part_id: str | None) -> tuple[str, ...]:
        """Give every part, or none for a part that is not there."""
        ids = tuple(part.part_id for part in at.parts)
        return ids if part_id is None or part_id in ids else ()

    def called(self, at: ArtifactAt, name: str) -> tuple[str, ...]:
        """Give the part of the box with this key, such as `b5`."""
        part = kept_board(at.parts).boxes.get(name)
        return () if part is None else (part.part_id,)

    def carried(self, at: ArtifactAt, part_id: str) -> tuple[str, ...]:
        """Give a part with what is under it. The board itself can't go.

        The arrows of a box that is taken out are on no board from then on, and
        the next change takes them out too.
        """
        return tuple(
            part.part_id
            for part in at.parts
            if part_id in (part.part_id, part.parent) and part.kind != BOARD
        )

    def written(self, at: ArtifactAt, scope: Sequence[str]) -> str:
        """Give the whole board as a model writes it."""
        return board_text(kept_board(at.parts).board)

    async def shown(self, at: ArtifactAt, part_id: str | None) -> str:
        """Give the whole board, with the id of each part."""
        kept = kept_board(at.parts)
        ids = {key: part.part_id for key, part in kept.boxes.items()}
        ids |= {f"{a}>{b}": part.part_id for (a, b), part in kept.arrows.items()}
        ids |= {f"group:{name}": part.part_id for name, part in kept.groups.items()}
        if kept.root:
            ids[""] = kept.root.part_id
        return board_text(kept.board, ids, near(at.parts, kept))

    async def rewrite(
        self, at: ArtifactAt, scope: Sequence[str], text: str, new_id: NewPartId
    ) -> tuple[ArtifactEdit, ...] | Unreadable:
        """Give the edits that make the board the one in `text`."""
        kept = kept_board(at.parts)
        board = read_board(text, unwritten=without_words(kept.board))
        if isinstance(board, Unreadable):
            return board
        return board_edits(kept, board, at.version, new_id)

    async def insert(
        self, at: ArtifactAt, place: Place, text: str, new_id: NewPartId
    ) -> tuple[ArtifactEdit, ...] | Unreadable:
        """Give the edits that add boxes and arrows, into a group or beside all."""
        kept = kept_board(at.parts)
        named = {part.part_id: key for key, part in kept.boxes.items()}
        pieces = pieces_in(text) or pieces_in_words(text, kept.board.boxes, named)
        if pieces is None:
            after = named.get(place.beside or "")
            return Unreadable((_how_to_add(kept.board, text.strip(), after),))
        more = read_added(pieces, kept.board, named)
        if isinstance(more, Unreadable):
            return more
        if not more.boxes and not more.arrows:
            return Unreadable(("Give the boxes or arrows to add.",))
        group = _group_at(kept, place.parent)
        boxes = tuple(replace(b, group=b.group or group) for b in more.boxes)
        drawn = {(arrow.start, arrow.end) for arrow in kept.board.arrows}
        twice = [a for a in more.arrows if (a.start, a.end) in drawn]
        if twice:
            return Unreadable(
                tuple(f"There is an arrow from {a.start} to {a.end}." for a in twice)
            )
        now = kept.board
        whole = Board(now.way, (*now.boxes, *boxes), (*now.arrows, *more.arrows))
        if full := too_full(whole):
            return Unreadable((full,))
        return board_edits(kept, whole, at.version, new_id)

    def arranged(
        self,
        at: ArtifactAt,
        part: ArtifactPart,
        asked: JsonObject,
        new_id: NewPartId,
    ) -> tuple[ArtifactEdit, ...] | Unreadable | None:
        """Give the edits for words you typed on a part, or all else for the board."""
        if set(asked) == {"text"}:
            return typed_edits(at, part, asked["text"])
        return by_hand_edits(at, asked, new_id) if part.kind == BOARD else None

    def word(self, at: ArtifactAt, part: ArtifactPart) -> str:
        """Give the plain word for a part."""
        if part.kind == BOARD:
            return "whiteboard"
        if part.kind in (GROUP, ARROW, DRAWING):
            return part.kind
        shape = part.settings.get("shape")
        return shape if shape in ("note", "text") else "box"

    def words(self, part: ArtifactPart) -> str:
        """Give what the part says, for the search."""
        return str(part.body.get("text", ""))

    def label(self, at: ArtifactAt, part_id: str) -> str:
        """Give a box's words, a group's name, or the boxes an arrow joins."""
        part = next((each for each in at.parts if each.part_id == part_id), None)
        if part is None or part.kind == BOARD:
            return at.head.title
        if part.kind == GROUP:
            return part.name
        if part.kind == DRAWING:
            return "A drawing"
        if part.kind != ARROW:
            return self.words(part) or f"An empty {self.word(at, part)}"
        words = {box.key: box.text for box in kept_board(at.parts).board.boxes}
        ends = (str(part.settings.get(end, "")) for end in ("from", "to"))
        return " to ".join(words.get(key) or key for key in ends)

    async def faults(self, at: ArtifactAt) -> tuple[str, ...]:
        """Name each question's arrow with no answer, and each new box left alone.

        One that stood alone before is so on purpose: told of it after every change, a
        model drew arrows that nobody asked for.
        """
        kept = kept_board(at.parts)
        board = kept.board
        words = {box.key: box for box in board.boxes}
        faults: list[str] = []
        joined = {key for ends in kept.arrows for key in ends}
        for arrow in board.arrows:
            asks = words.get(arrow.start)
            if asks and asks.shape == "question" and not arrow.text:
                part = kept.arrows[arrow.start, arrow.end]
                faults.append(
                    f"The arrow {part.part_id} out of the question {arrow.start} "
                    "doesn't say its answer."
                )
        for box in board.boxes:
            part = kept.boxes[box.key]
            is_new = at.version in (part.layout_since, part.contents_since)
            needs_one = not box.group and box.shape not in ("note", "text")
            if is_new and needs_one and box.key not in joined and len(board.boxes) > 1:
                faults.append(
                    f"The box {box.key} ({part.part_id}), "
                    f"{quoted(box.text)}, has no arrow."
                )
        return tuple(faults)

    async def results(self, at: ArtifactAt) -> tuple[str, ...]:
        """Give nothing: a whiteboard works out nothing."""
        return ()


# What names boxes, or is more than one line of words, is no text of one new box.
_NOT_ONE_BOX = re.compile(r"[{}\[\]|\n]|->|→|\b[a-z]\d{1,3}\b|^arrow\b", re.I)


def _how_to_add(board: Board, said: str, after: str | None) -> str:
    """Show the text that adds a box to this very board, with ids that fit it.

    Words alone are never drawn, since they can be an order as well. A model that was
    told only how a box is written sent them again. So it is given them as a box, and
    says by sending it that it means one.
    """
    may_be_one = 0 < len(said) <= LONGEST_TEXT and not _NOT_ONE_BOX.search(said)
    free = free_key([box.key for box in board.boxes])
    words = said if may_be_one else "..."
    new: dict[str, JsonValue] = {"boxes": [{"id": free, "text": words}]}
    if board.boxes:
        new["arrows"] = [{"from": after or board.boxes[-1].key, "to": free}]
    example = json.dumps(new, ensure_ascii=False)
    if may_be_one:
        return (
            f"Words alone are not read. To have these stand in a box, send {example}."
        )
    return f"Give only what is new, as JSON such as {example}."


def _group_at(kept: KeptBoard, parent: str | None) -> str:
    names = {part.part_id: name for name, part in kept.groups.items()}
    return names.get(parent or "", "")
