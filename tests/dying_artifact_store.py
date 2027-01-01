"""An artifact store whose process dies right after a save, for the tests of a kill."""

from lamplighter.ports import (
    ArtifactChange,
    ArtifactStore,
    Asker,
    ChangedBy,
    Failure,
    NewArtifact,
    SavedVersion,
)
from tests.kill_kit import Killed


class DiesOnce:
    """A store whose process dies right after it saved something, once."""

    def __init__(self, store: ArtifactStore) -> None:
        self._store = store
        self.alive = False

    async def make(self, new: NewArtifact) -> SavedVersion | Failure:
        return self._after(await self._store.make(new))

    async def save(self, change: ArtifactChange) -> SavedVersion | Failure:
        return self._after(await self._store.save(change))

    def _after(self, done: SavedVersion | Failure) -> SavedVersion | Failure:
        if not self.alive:
            self.alive = True
            raise Killed
        return done

    async def delete(
        self, artifact_id: str, by: ChangedBy, asker: Asker
    ) -> None | Failure:
        return await self._store.delete(artifact_id, by, asker)

    async def bring_back(
        self, artifact_id: str, by: ChangedBy, asker: Asker
    ) -> None | Failure:
        return await self._store.bring_back(artifact_id, by, asker)

    async def empty(self, artifact_id: str, by: ChangedBy) -> None | Failure:
        return await self._store.empty(artifact_id, by)
