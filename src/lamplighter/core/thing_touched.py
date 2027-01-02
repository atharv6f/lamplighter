"""The name you know a skill or a job by, from what a call touched. Pure.

The rules and the record know a skill as `skill:short-letters`, so that it
is never taken for a job or a file of that name. Whatever you read says
`short-letters`.
"""

# Told by the tool and never by the target alone: a file may be named "job:a".
# `run_job` is left out, since "changed: the job a" would not be so.
_KINDS = {
    "propose_skill": "skill",
    "change_skill": "skill",
    "propose_job": "job",
    "change_job": "job",
}


def plain_target(tool: str, target: str) -> str:
    """Give what a call touched, a skill or a job by its name alone."""
    kind = _KINDS.get(tool)
    return target if kind is None else target.removeprefix(f"{kind}:")


def tool_and_target(tool: str, target: str) -> str:
    """Name a call in a sentence: "the skill short-letters", or its tool and target."""
    kind = _KINDS.get(tool)
    return f"the {kind} {plain_target(tool, target)}" if kind else f"{tool} {target}"
