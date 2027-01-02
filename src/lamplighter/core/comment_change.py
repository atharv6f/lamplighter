"""The one tool of a comment's helper, which checks a new text and changes nothing.

The text it accepts stays in the helper's log. The change is made once the
helper has ended, together with its answer.
"""

import re
from collections.abc import Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass
from itertools import count

from lamplighter.core.artifact_edits import edited_parts, with_edits
from lamplighter.core.artifact_tabs import into_tab
from lamplighter.core.comment_texts import (
    ALREADY_SO,
    CHANGE,
    CHANGE_DESCRIPTION,
    CHANGE_TEXT,
    HOW_IT_GOES,
    KEPT,
    KEPT_INSTEAD,
    MOST_LOST_NAMED,
    PART_OUT,
    kept_with_faults,
    kept_with_remarks,
    others_lost,
    problems_text,
)
from lamplighter.core.parts_lost import (
    names_of,
    never_shown,
    says_something,
    taken_out,
    written_over,
)
from lamplighter.ports import (
    ROW,
    ArtifactAt,
    ArtifactEdit,
    ArtifactForm,
    ArtifactPart,
    ArtifactType,
    Failure,
    JsonObject,
    Plan,
    ServerQuestion,
    TakeOutPart,
    ToolEntry,
    ToolResult,
    ToolSpec,
    Unreadable,
    artifact_part_id_for,
)

_SOURCE = "comment_change"
_OUTPUT_CAP = 4_000
# The types whose parts are each a thing of their own. A shorter section of a document
# has fewer paragraphs, and nobody lost one.
_PARTS_STAND_ALONE: tuple[ArtifactType, ...] = ("sheet", "whiteboard")
# A fault names its part by an id, which the helper never saw and might repeat
# to you.
_PART_ID = re.compile(r"\s*\(?\bp-[0-9a-f]{12}\b\)?:?")
_ENTRY = ToolEntry(
    spec=ToolSpec(
        name=CHANGE,
        description=CHANGE_DESCRIPTION,
        arguments_schema={
            "type": "object",
            "properties": {"text": {"type": "string", "description": CHANGE_TEXT}},
            "required": ["text"],
            "additionalProperties": False,
        },
    ),
    action_class="read",
    output_cap=_OUTPUT_CAP,
    taints=False,
    outward=False,
    outside=False,
    seen_by_others=False,
)


@dataclass(frozen=True, slots=True)
class CommentChange:
    """What one message lets its helper change: these parts, as they then read.

    `part_id` is the part the comment is on, or None for one on everything.
    `message_id` is the message's. The ids of new parts are worked out from
    it, so the same text gives the same edits each time. `at` may be one tab alone,
    and `saved_as` gives its edits as those of the whole artifact.
    """

    form: ArtifactForm
    at: ArtifactAt
    scope: tuple[str, ...]
    part_id: str | None
    message_id: str

    async def edits(self, text: str) -> tuple[ArtifactEdit, ...] | Unreadable | Failure:
        """Give the edits that make the parts say `text`, or take the part out."""
        if self.part_id is not None and self._says_nothing(text):
            # An empty row of a sheet or an empty whiteboard can't be read.
            gone = self._gone(self.part_id)
            if gone:
                return await self._with_what_joins_it(self.part_id, gone)
        edits = await self._rewrite(self.at, self.scope, text)
        if isinstance(edits, tuple) and self._empties_its_row(edits):
            # A model that is asked to take a row out may empty its cells instead,
            # and say that the row is gone. One you wanted blank goes too: Undo
            # brings it back.
            return self._gone(self.scope[0])
        return edits

    def saved_as(self, edits: tuple[ArtifactEdit, ...]) -> tuple[ArtifactEdit, ...]:
        """Give the edits as the store takes them."""
        return into_tab(edits, self.at.tab)

    def can_go(self) -> bool:
        """Say whether the comment is on a part that can be taken out.

        A page's one part can't, and neither can a board itself.
        """
        part_id = self.part_id
        return part_id is not None and bool(self.form.carried(self.at, part_id))

    async def others_lost(self, edits: Sequence[ArtifactEdit]) -> tuple[str, ...]:
        """Give the parts that `edits` lose and the comment isn't on.

        A part that is written over is lost like one that is taken out. What has to go
        with the comment's own part, such as the arrows of a box, is not among them,
        and neither is a part that says nothing.
        """
        if self.form.type not in _PARTS_STAND_ALONE:
            return ()
        lost = taken_out(edits)
        if lost:
            lost -= await self._goes_anyway(lost)
        lost |= written_over(self.at, edits)
        return tuple(
            part.part_id
            for part in self.at.parts
            # A column's text can hold a rule for the rows. They are not in the text,
            # so it can't have left them out.
            if part.part_id in lost.intersection(self.scope)
            and part.part_id != self.part_id
            and says_something(part)
        )

    async def _goes_anyway(self, out: AbstractSet[str]) -> set[str]:
        found = never_shown(self.at, self.form, out)
        if self.part_id in out:
            alone = await self.edits("")
            joined = taken_out(alone) if isinstance(alone, tuple) else set[str]()
            # A text that drops a group and only some of its boxes may have
            # forgotten those.
            if joined <= out:
                found |= joined
        return found

    def _says_nothing(self, text: str) -> bool:
        # A row is an object, so a model may write an empty one, or null, for none.
        bare = "".join(text.split())
        return not bare or (bare in ("{}", "null") and self._row() is not None)

    def _row(self) -> ArtifactPart | None:
        """Give the row the comment is on, when it is on one alone."""
        if self.scope != (self.part_id,):
            return None
        parts = (p for p in self.at.parts if p.part_id == self.part_id)
        return next((p for p in parts if p.kind == ROW), None)

    def _empties_its_row(self, edits: Sequence[ArtifactEdit]) -> bool:
        row = self._row()
        if row is None or not row.body or row.part_id not in edited_parts(edits):
            return False
        after = with_edits(self.at, edits).parts
        return any(p.part_id == self.part_id and not p.body for p in after)

    def _gone(self, part_id: str) -> tuple[ArtifactEdit, ...]:
        # What goes with a part is less than its scope: a box alone, and not
        # the board it is on. Parts that an earlier answer to the same comment
        # added go too, since the helper was shown them as part of this one.
        form, at = self.form, self.at
        added = set(self.scope) - set(form.scope(at, part_id))
        gone = {id for each in (part_id, *added) for id in form.carried(at, each)}
        return tuple(
            TakeOutPart(part.part_id, at.version)
            for part in at.parts
            if part.part_id in gone and part.parent not in gone
        )

    async def _with_what_joins_it(
        self, part_id: str, gone: tuple[ArtifactEdit, ...]
    ) -> tuple[ArtifactEdit, ...]:
        # Where a change of one part may touch others, those may need it. The
        # arrows of a box go in the same save as the box, so one Undo brings
        # all of them back.
        form, at = self.form, self.at
        if set(form.scope(at, part_id)) == set(form.carried(at, part_id)):
            return gone
        left = with_edits(at, gone)
        text = form.written(left, form.scope(left, None))
        edits = await self._rewrite(at, form.scope(at, None), text)
        # What is left can't be read when its last part went.
        return edits if isinstance(edits, tuple) else gone

    async def _rewrite(
        self, at: ArtifactAt, scope: Sequence[str], text: str
    ) -> tuple[ArtifactEdit, ...] | Unreadable | Failure:
        numbers = count(1)
        return await self.form.rewrite(
            at,
            scope,
            text,
            lambda: artifact_part_id_for(self.message_id, next(numbers)),
        )


class CommentTools:
    """Offers `change`, for one message to one helper. Satisfies ToolProvider."""

    def __init__(self, change: CommentChange) -> None:
        """Check each text against what `change` lets the helper change."""
        self._change = change
        self._asked: tuple[ArtifactEdit, ...] | None = None
        self._kept_one = False

    def list_tools(self) -> tuple[ToolEntry, ...]:
        """Give the one entry."""
        return (_ENTRY,)

    def target(self, name: str, arguments: JsonObject) -> str:
        """Name what a call touches, which is nothing yet."""
        del name, arguments
        return "comment"

    async def call(
        self, name: str, arguments: JsonObject, confirmed: str | None = None
    ) -> ToolResult | ServerQuestion | Failure:
        """Say whether the text can be put in, and what it would leave wrong."""
        del confirmed
        text = arguments.get("text")
        if name != CHANGE or not isinstance(text, str):
            return _not_here(name)
        edits = await self._change.edits(text)
        if isinstance(edits, Failure):
            return edits
        if isinstance(edits, Unreadable):
            how = (HOW_IT_GOES,) if self._change.can_go() else ()
            said = problems_text((*edits.problems, *how))
            return ToolResult(said, is_error=True, effect="none", refused=True)
        if not edits and not self._kept_one:
            # Told "Kept.", it would say that it had made the change. After a change
            # that was kept, the old text is how it takes that one back.
            said = ALREADY_SO
            return ToolResult(said, is_error=True, effect="none", refused=True)
        lost = await self._change.others_lost(edits)
        if lost and edits != self._asked:
            # Most often it wrote only what is new. The same again is meant: they may
            # have asked for these to go. After a restart it is asked once more.
            self._asked = edits
            # Each name of a row takes a reading of the whole sheet.
            named = lost[:MOST_LOST_NAMED]
            names = names_of(self._change.at, self._change.form, named)
            said = others_lost(names, len(lost) - len(named))
            return ToolResult(said, is_error=True, effect="none", refused=True)
        kept = KEPT_INSTEAD if self._kept_one else KEPT
        if self._change.part_id in taken_out(edits):
            kept = PART_OUT
        self._kept_one = True
        faults = await self._new_faults(edits)
        if not faults:
            said = kept
        elif self._change.form.type == "whiteboard":
            # What a board leaves open is often for you to say, as an arrow's answer.
            said = kept_with_remarks(kept, faults)
        else:
            said = kept_with_faults(faults)
        return ToolResult(said, is_error=False, effect="none")

    async def _new_faults(self, edits: Sequence[ArtifactEdit]) -> tuple[str, ...]:
        # Only what this change would make wrong: the rest is not the helper's
        # to put right. A check that can't be made says nothing.
        form, at = self._change.form, self._change.at
        before = await form.faults(at)
        after = await form.faults(with_edits(at, edits))
        if isinstance(before, Failure) or isinstance(after, Failure):
            return ()
        return tuple(_PART_ID.sub("", each) for each in after if each not in before)

    async def plan(
        self, name: str, arguments: JsonObject
    ) -> Plan | ToolResult | Failure:
        """Refuse: no tool here changes anything."""
        del arguments
        return _not_here(name)

    async def apply(
        self, name: str, arguments: JsonObject, plan: Plan, confirmed: str | None = None
    ) -> ToolResult | ServerQuestion | Failure:
        """Refuse: no tool here changes anything."""
        del arguments, plan, confirmed
        return _not_here(name)

    async def check(self, probe: JsonObject) -> bool | None:
        """Say that nothing is known of a change, since none is made."""
        del probe
        return None


def _not_here(name: str) -> Failure:
    return Failure(
        kind="invalid_input",
        effect="none",
        message=f"The tool {name} is not offered here.",
        source=_SOURCE,
    )
