"""Names the part a comment is on, as you know it, such as by its heading."""

from lamplighter.core.artifact_parts import ArtifactParts
from lamplighter.ports import ArtifactAt, ArtifactComment, Failure


async def comment_label(
    artifacts: ArtifactParts, comment: ArtifactComment, now: ArtifactAt | None
) -> str | None | Failure:
    """Give the name of the comment's part, or None when it is on no one part.

    `now` is the artifact as it is. A part that has gone is named as it read
    when you wrote the comment.
    """
    part_id = comment.part_id
    if now is None or part_id is None or now.head.type not in artifacts.forms:
        return None
    form = artifacts.forms[now.head.type]
    if not _has(now, part_id):
        then = await artifacts.library.get_at(comment.artifact_id, comment.at_version)
        if then is None or isinstance(then, Failure):
            return then
        now = then
    return form.label(now, part_id) if _has(now, part_id) else None


def _has(at: ArtifactAt, part_id: str) -> bool:
    return any(part.part_id == part_id for part in at.parts)
