"""Builds the spec of a coding session's run from a chat's spec and its copy."""

import dataclasses
import hashlib
from dataclasses import dataclass

from lamplighter.core.coding_text import coding_text
from lamplighter.core.run_spec import RunSpec
from lamplighter.ports import (
    JsonObject,
    TestRules,
    WorkspaceHandle,
    saved_json,
)


@dataclass(frozen=True, slots=True)
class CodingLimits:
    """A coding run's four limits, which take the place of `[run]`'s.

    Model calls, seconds of model and tool calls, tokens, and millionths
    of a dollar, as the `[code]` table gives them.
    """

    max_steps: int
    max_seconds: int
    max_tokens: int
    max_micro_dollars: int


# The system prompt and the order of authority, as `front_texts` puts them.
_FIRST_TEXTS = 2


def coding_spec(
    spec: RunSpec,
    handle: WorkspaceHandle,
    rules: TestRules,
    limits: CodingLimits,
    wall: JsonObject,
) -> RunSpec:
    """Give the spec of a run in the copy a handle names. Pure.

    The run works in the copy, behind `wall`, the copy's executor's record
    of its wall, with the copy's frozen set and the repository's test
    rules. It is private when the chat's spec or the copy is, keeps
    `[code]`'s limits, and reads a text about its copy right after the
    order of authority. Its config id is worked out from the chat's and
    from all of these, so a coding run found open after a restart is
    carried on only in the same copy under the same rules. Its portable
    config id stays the chat's: `[code]` is a setting of this Mac, as the
    work folder is, so it is in the full id alone.
    """
    private = spec.private or handle.private
    # The taint mark is left out: a run that reads outside text marks its
    # copy, and its own config must not change for that.
    copy = dataclasses.replace(handle, tainted=False, private=private)
    hashed = saved_json(
        {
            "coding": spec.config_id,
            "workspace": copy,
            "tests": rules,
            "limits": limits,
            "wall": wall,
        }
    )
    return dataclasses.replace(
        spec,
        config_id=hashlib.sha256(hashed.encode("utf-8")).hexdigest(),
        private=private,
        system_texts=_with_coding_text(spec.system_texts, coding_text(handle, rules)),
        work_dir=handle.folder,
        wall=wall,
        workspace=handle,
        frozen=handle.frozen,
        tests=rules,
        max_steps=limits.max_steps,
        max_seconds=limits.max_seconds,
        max_tokens=limits.max_tokens,
        max_micro_dollars=limits.max_micro_dollars,
    )


def _with_coding_text(texts: tuple[str, ...], text: str) -> tuple[str, ...]:
    # The front's texts start with the system prompt and the order of
    # authority, and the coding text comes right after them, before your
    # standing instructions and the skills.
    return (*texts[:_FIRST_TEXTS], text, *texts[_FIRST_TEXTS:])
