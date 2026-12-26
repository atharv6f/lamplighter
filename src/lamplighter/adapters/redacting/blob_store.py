"""A blob store that scrubs the secrets in use out of every saved text."""

from lamplighter.adapters.redacting.forms import Redaction
from lamplighter.ports import BlobHandle, BlobStore, Failure

_STORE = "blob store"
# The media type of an undo copy: the bytes of a file, put back as they are.
_FILE_COPY = "application/octet-stream"


class RedactingBlobStore:
    """Scrubs each blob, or refuses an undo copy with a hit. Satisfies BlobStore."""

    def __init__(self, inner: BlobStore, redaction: Redaction) -> None:
        """Save into `inner`, with the forms of `redaction` taken out."""
        self._inner = inner
        self._redaction = redaction

    async def put(self, data: bytes, media_type: str) -> BlobHandle | Failure:
        """Save the bytes scrubbed. An undo copy with a hit is `invalid_input`.

        A copy with a placeholder in it would put a broken file back, so none
        is kept.
        """
        if media_type != _FILE_COPY:
            return await self._inner.put(self._redaction.data(_STORE, data), media_type)
        if self._redaction.has_hit(data):
            return Failure(
                kind="invalid_input",
                effect="none",
                message="This file holds a secret's value, so no undo copy is kept.",
                source="redacting",
            )
        return await self._inner.put(data, media_type)

    async def get(self, handle: BlobHandle) -> bytes | Failure:
        """Give what `inner` gives."""
        return await self._inner.get(handle)

    async def exists(self, handle: BlobHandle) -> bool | Failure:
        """Give what `inner` gives."""
        return await self._inner.exists(handle)

    async def held_as(self, sha256: str) -> BlobHandle | None | Failure:
        """Give what `inner` gives."""
        return await self._inner.held_as(sha256)

    async def renew(self, handle: BlobHandle) -> bool | Failure:
        """Give what `inner` gives."""
        return await self._inner.renew(handle)
