"""Builds a child's run spec from its parent's spec and the brief its call saved."""

import dataclasses
import hashlib

from lamplighter.core.harness_texts import AUTHORITY_ORDER
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.sub_run_brief import SubRunBrief
from lamplighter.core.sub_run_kinds import KINDS, kind_row
from lamplighter.ports import canonical_json


def child_spec(parent: RunSpec, brief: SubRunBrief) -> RunSpec:
    """Give the spec of the child a brief starts. Pure.

    The child keeps its parent's privacy, rules, models, routes, wall and
    folders, so it may do no more than its parent may. It gets its kind's
    system text with the order of authority, and nothing of its parent's
    front: no standing instructions, no skills, and no memory. In a coding
    session it works in its parent's copy with the same frozen set, but
    holds no workspace of its own, since only the root saves. It starts no
    sub-run of its own, so its tools are its kind's and nothing else. Its
    config id is worked out from the parent's, the kind's row, the limits
    and the depth, so a child found open under a parent whose config has
    changed since is ended, not carried on under new settings. The
    child's settings, such as a reader's site, are in its config id too.
    """
    kind = KINDS[brief.kind]
    limits = [
        brief.max_steps,
        brief.max_seconds,
        brief.max_tokens,
        brief.max_micro_dollars,
    ]
    hashed = canonical_json(
        [
            "sub_run",
            parent.config_id,
            kind_row(kind),
            limits,
            brief.depth,
            brief.settings,
        ]
    )
    return dataclasses.replace(
        parent,
        config_id=hashlib.sha256(hashed.encode("utf-8")).hexdigest(),
        system_texts=(kind.system, AUTHORITY_ORDER),
        max_steps=brief.max_steps,
        max_seconds=brief.max_seconds,
        max_tokens=brief.max_tokens,
        max_micro_dollars=brief.max_micro_dollars,
        memory=None,
        sub_runs=(),
        site_names=(),
        sub_run_kind=kind.name,
        depth=brief.depth,
        workspace=None,
        asked=None,
        shows_reply=False,
        for_job=False,
        artifact_types=(),
        asks_you=False,
        go_without=(),
    )
