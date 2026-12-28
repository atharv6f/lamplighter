"""The one tool of a comment's helper, which checks a new text and changes nothing.

The text it accepts stays in the helper's log. The change is made once the
helper has ended, together with its answer.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import count

from lamplighter.core.artifact_edits import with_edits
from lamplighter.core.comment_texts import (
    CHANGE,
    CHANGE_DESCRIPTION,
    CHANGE_TEXT,
    KEPT,
    kept_with_faults,
    problems_text,
)
from lamplighter.ports import (
    ArtifactAt,
    ArtifactEdit,
    ArtifactForm,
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
    it, so the same text gives the same edits each time.
    """

    form: ArtifactForm
    at: ArtifactAt
    scope: tuple[str, ...]
    part_id: str | None
    message_id: str

    async def edits(self, text: str) -> tuple[ArtifactEdit, ...] | Unreadable | Failure:
        """Give the edits that make the parts say `text`, or take the part out."""
        if self.part_id is not None and not text.strip():
            # An empty row of a sheet or an empty whiteboard can't be read.
            gone = self._gone(self.part_id)
            if gone:
                return await self._with_what_joins_it(self.part_id, gone)
        return await self._rewrite(self.at, self.scope, text)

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
            said = problems_text(edits.problems)
            return ToolResult(said, is_error=True, effect="none", refused=True)
        faults = await self._new_faults(edits)
        said = kept_with_faults(faults) if faults else KEPT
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
