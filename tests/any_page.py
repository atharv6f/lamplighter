"""A finder that lets a job keep any page, for a test of something else."""

from lamplighter.ports import ArtifactHead


async def any_page(artifact_id: str, kept_here: bool) -> ArtifactHead:
    """Give a page under this id."""
    return a_page(artifact_id, kept_here)


def a_page(artifact_id: str, kept_here: bool = False) -> ArtifactHead:
    """Give what the store says of a made-up page of yours, the training log."""
    at = "2026-12-01T09:00:00.000Z"
    return ArtifactHead(
        artifact_id=artifact_id,
        type="page",
        title="Training log",
        kept_here=kept_here,
        outside=False,
        version=1,
        made_at=at,
        changed_at=at,
        deleted_at=None,
    )
