"""The wire of the one look-up of saved things: a reader for each kind."""

from lamplighter.adapters.sqlite import (
    SqliteArtifactLibrary,
    SqliteChangeStore,
    SqliteDeletedStore,
    SqliteFolderStore,
    SqliteJobStore,
)
from lamplighter.app.connector_limits import connector_limits
from lamplighter.app.link.own_parts import WireSources
from lamplighter.app.link.wire_comments import wire_comments
from lamplighter.app.link.wire_memory import wire_memory
from lamplighter.app.readers import (
    AccountReader,
    ArtifactReader,
    ChatReader,
    CommentReader,
    FactReader,
    FolderReader,
    JobReader,
    SkillReader,
)
from lamplighter.core import Things


def wire_things(sources: WireSources) -> Things:
    """Give the look-up, in the service and in the reader alike."""
    stores = sources.stores
    deleted = SqliteDeletedStore(stores.connection)
    return Things(
        {
            "chat": ChatReader(stores.log, deleted),
            "job": JobReader(
                SqliteJobStore(stores.connection),
                deleted,
                stores.jobs,
                SqliteChangeStore(stores.connection),
            ),
            "fact": FactReader(wire_memory(sources).store),
            "skill": SkillReader(sources.configs, sources.rollout),
            "folder": FolderReader(SqliteFolderStore(stores.connection), deleted),
            "account": AccountReader(
                sources.config.context.own_dir,
                sources.config.store.dir,
                connector_limits(sources.config),
            ),
            "artifact": ArtifactReader(SqliteArtifactLibrary(stores.connection)),
            "comment": CommentReader(
                wire_comments(sources).artifacts.comments,
                SqliteArtifactLibrary(stores.connection),
                deleted,
            ),
        }
    )
