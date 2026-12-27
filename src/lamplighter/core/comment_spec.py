"""Builds the run spec of a comment's helper from the spec of a chat."""

import dataclasses
import hashlib

from lamplighter.core.comment_texts import CHANGE, comment_system
from lamplighter.core.harness_texts import AUTHORITY_ORDER
from lamplighter.core.policy import Rule
from lamplighter.core.run_spec import RunSpec
from lamplighter.ports import ArtifactForm, canonical_json

# Enough for a change, a few tries at a text that can't be read, and an answer.
MOST_STEPS = 8
# Its one tool changes nothing, so no table of yours has a say in it.
_RULES = (Rule("comment_change", "allow", tool=CHANGE),)


def comment_spec(chat: RunSpec, form: ArtifactForm) -> RunSpec:
    """Give the spec of a helper that works on one type of artifact. Pure.

    It keeps the chat's models, routes and privacy. It gets nothing of the
    chat's front: no standing instructions, no skills and no memory, and it
    has one tool. It makes no artifact itself. Its config id is its own,
    worked out from the chat's and what differs, so no reader of the log
    takes its requests for a chat's.
    """
    system = (f"{comment_system(form.type)}\n\n{form.how_to}", AUTHORITY_ORDER)
    hashed = canonical_json(["comment", chat.config_id, *system, MOST_STEPS])
    return dataclasses.replace(
        chat,
        kind="comment",
        config_id=hashlib.sha256(hashed.encode("utf-8")).hexdigest(),
        system_texts=system,
        rules=_RULES,
        max_steps=MOST_STEPS,
        memory=None,
        sub_runs=(),
        site_names=(),
        connector_sets=(),
        preloaded_sets=(),
        screen=None,
        tool_descriptions=(),
        artifact_types=(),
        # You answer it under the comment, and it waits for nothing.
        asks_you=False,
    )
