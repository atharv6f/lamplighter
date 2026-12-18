"""The anchor of the trial copy and of tests: a folder in the store's folder. An Anchor.

Any program running as you can write it, so a key there proves nothing.
A service that takes it says the signed confirmation is off. It reads
the same files as the anchor on your Mac, with none of its checks of
who may write them.
"""

import asyncio
import os
from pathlib import Path

from lamplighter.adapters.anchor_files import (
    MAX_KEY_FILE_BYTES,
    is_key_name,
    key_in_file,
)
from lamplighter.ports import AnchoredKeys
from lamplighter.ports.owner_records import KeyAnchor

# The folder in the store's folder that holds the keys.
STORE_KEY_FOLDER = "anchor_keys"


class StoreKeyFolder:
    """Reads the keys in `anchor_keys` in a store's folder. Satisfies Anchor."""

    def __init__(self, store: Path) -> None:
        """Read the keys of the store in `store`."""
        self.kind: KeyAnchor = "store"
        self._folder = store / STORE_KEY_FOLDER

    async def read(self) -> AnchoredKeys:
        """Give the keys the folder holds, and the files that are not keys."""
        return await asyncio.to_thread(self._read)

    def _read(self) -> AnchoredKeys:
        try:
            names = sorted(os.listdir(self._folder))
        except FileNotFoundError:
            return AnchoredKeys(())
        except OSError as error:
            line = f"{self._folder} cannot be listed: {error.strerror}."
            return AnchoredKeys((), (line,), checked=False)
        keys: list[str] = []
        problems: list[str] = []
        checked = True
        for name in names:
            path = self._folder / name
            try:
                key = _key(path) if is_key_name(name) else None
            except OSError as error:
                problems.append(f"{path} cannot be read: {error.strerror}.")
                checked = False
                continue
            if key is None:
                problems.append(f"{path} is not a key's file.")
            else:
                keys.append(key)
        return AnchoredKeys(tuple(keys), tuple(problems), checked)


def _key(path: Path) -> str | None:
    # The key the file holds, if it is one. It may raise OSError.
    with open(path, "rb") as opened:
        data = opened.read(MAX_KEY_FILE_BYTES + 1)
    return key_in_file(path.name, data)
