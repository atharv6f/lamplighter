"""What a client sends in pieces, held until the last piece is here."""

import base64

from lamplighter.ports.owner_link import Refusal, refusal

_BAD_SIZE = "size: must be 1 or more, and the same for every piece."
_NOT_BASE64 = "base64: not base64."
_OUT_OF_ORDER = "offset: must be where the last piece ended, or 0 to start over."
_PAST_THE_END = "base64: goes past the size."


class Pieces:
    """The bytes that came so far of each upload."""

    def __init__(self, most_held: int) -> None:
        """Hold nothing yet, and never more than `most_held` bytes for long.

        Past it, the upload started first is dropped, so a client that stops
        part way cannot fill the memory.
        """
        self._most_held = most_held
        # Oldest first, by the upload's id: its whole size, and what came.
        self.coming: dict[str, tuple[int, bytearray]] = {}

    def add(
        self, upload: str, size: int, offset: int, piece_base64: str
    ) -> bytearray | Refusal:
        """Take one piece, and give all that is here of its upload.

        A piece out of order is `bad_request`, and the client starts the
        upload over. The upload is forgotten once the whole of it is given.
        """
        if size < 1:
            return refusal("bad_request", _BAD_SIZE)
        try:
            piece = base64.b64decode(piece_base64, validate=True)
        # Also the error for a letter outside ASCII.
        except ValueError:
            return refusal("bad_request", _NOT_BASE64)
        if offset == 0:
            # Taken out first, so an upload started over is the newest again.
            self.coming.pop(upload, None)
            self.coming[upload] = (size, bytearray())
        whole, held = self.coming.get(upload, (size, bytearray()))
        if whole != size:
            return refusal("bad_request", _BAD_SIZE)
        if offset != len(held):
            return refusal("bad_request", _OUT_OF_ORDER)
        if len(held) + len(piece) > size:
            return refusal("bad_request", _PAST_THE_END)
        held.extend(piece)
        self._drop_oldest(upload)
        if len(held) == size:
            del self.coming[upload]
        return held

    def _drop_oldest(self, keep: str) -> None:
        total = sum(len(held) for _, held in self.coming.values())
        for upload in [upload for upload in self.coming if upload != keep]:
            if total <= self._most_held:
                return
            total -= len(self.coming.pop(upload)[1])
