"""A blob handle read back from saved JSON, wherever in a row it sits."""

from typing import Any, cast

from lamplighter.ports import BlobHandle, is_hash


def handle_of(value: object) -> BlobHandle | None:
    """Give the blob handle a saved value is, or None for any other value."""
    if not isinstance(value, dict):
        return None
    fields = cast(dict[str, Any], value)
    sha256, size, media_type = (
        fields.get("sha256"),
        fields.get("size"),
        fields.get("media_type"),
    )
    if not (
        isinstance(sha256, str)
        and is_hash(sha256)
        and type(size) is int
        and isinstance(media_type, str)
    ):
        return None
    return BlobHandle(sha256, size, media_type)
