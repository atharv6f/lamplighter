"""Names the part a comment is on, as you know it, such as by its heading."""

from lamplighter.core.artifact_parts import ArtifactParts
from lamplighter.core.artifact_tabs import view_on
from lamplighter.core.tabbed_form import TabbedForm
from lamplighter.ports import ArtifactAt, ArtifactComment, Failure

# As many as the app shows of a part's name.
_MOST_OF_A_THING = 60


async def comment_label(
    artifacts: ArtifactParts, comment: ArtifactComment, now: ArtifactAt | None
) -> str | None | Failure:
    """Give the name of the comment's part, or None when it is on no one part.

    `now` is the artifact as it is. The part is named as it read when you wrote
    the comment, which its answer may have changed since. What its name takes from
    parts beside it, such as the boxes an arrow joins, may be as it is now.
    What a comment is on in a page is no part, so its own first words name it.
    """
    part_id = comment.part_id
    marked = comment.marked
    if now is None or part_id is None or now.head.type not in artifacts.forms:
        return None
    if (
        view_on(now, part_id)[0].head.type == "page"
        and marked is not None
        and marked.words
    ):
        return " ".join(marked.words.split())[:_MOST_OF_A_THING]
    named = now
    if not _reads_as_before(now, part_id, comment.at_version):
        # Read only when it has to be: a long sheet takes a while at each version.
        then = await artifacts.library.get_at(comment.artifact_id, comment.at_version)
        if isinstance(then, Failure):
            return then
        if then is not None and _has(then, part_id):
            named = then
    form = TabbedForm(artifacts.forms, now.head.type)
    return form.label(named, part_id) if _has(named, part_id) else None


def _reads_as_before(now: ArtifactAt, part_id: str, version: int) -> bool:
    # With all that is under it: a slide is named by its heading.
    if not _has(now, part_id):
        return False
    under = {part_id}
    for part in now.parts:
        if part.part_id in under or part.parent in under:
            under.add(part.part_id)
            if max(part.contents_since, part.layout_since) > version:
                return False
    return True


def _has(at: ArtifactAt, part_id: str) -> bool:
    return any(part.part_id == part_id for part in at.parts)
