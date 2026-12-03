"""One harness process asking the broker for a token, for the two-process tests.

Run as `python -m tests.refresh_process <store> <lock folder> <endpoint> [kill]`.
It prints the token it was given, or the failure's kind. The store is a
JSON file of made-up items, which `FileSecrets` reads and replaces whole,
as the Keychain keeps each item whole. `kill` is `before_put` or
`after_put`: the process dies at that point of its first save, as a kill
would leave it.
"""

import asyncio
import json
import os
import sys
from dataclasses import replace
from pathlib import Path

import httpx

from lamplighter.adapters import SystemClock
from lamplighter.adapters.broker import OAuthBroker, ServerSignIn
from lamplighter.ports import Failure, HttpServer, Secret
from tests.broker_world import SIGN_IN, URL


class FileSecrets:
    """Secrets in one JSON file. Satisfies SecretStore, for these tests only."""

    def __init__(self, path: Path, kill: str | None) -> None:
        self._path = path
        self._kill = kill

    def get(self, name: str) -> Secret | Failure:
        values = json.loads(self._path.read_text())
        if name not in values:
            return Failure("needs_user", "none", f"There is no secret {name}.", "x")
        return Secret(name, values[name])

    def put(self, name: str, value: Secret) -> None | Failure:
        if self._kill == "before_put":
            os._exit(9)
        values = json.loads(self._path.read_text())
        values[name] = value.reveal()
        fresh = self._path.with_name(f"{self._path.name}.{os.getpid()}")
        fresh.write_text(json.dumps(values))
        os.replace(fresh, self._path)
        if self._kill == "after_put":
            os._exit(9)
        return None

    def remove(self, name: str) -> None | Failure:
        values = json.loads(self._path.read_text())
        values.pop(name, None)
        fresh = self._path.with_name(f"{self._path.name}.{os.getpid()}")
        fresh.write_text(json.dumps(values))
        os.replace(fresh, self._path)
        return None


async def main(store: str, lock_folder: str, endpoint: str, kill: str | None) -> None:
    sign_in = replace(SIGN_IN, token_endpoint=endpoint)
    async with httpx.AsyncClient(trust_env=False) as http:
        broker = OAuthBroker(
            {"notes": ServerSignIn(HttpServer("http", URL), sign_in)},
            FileSecrets(Path(store), kill),
            SystemClock(),
            http,
            lock_folder,
            lambda secret: None,
        )
        got = await broker.token("notes")
    print(got.reveal() if isinstance(got, Secret) else got.kind, flush=True)


if __name__ == "__main__":
    store, lock_folder, endpoint, *kill = sys.argv[1:]
    asyncio.run(main(store, lock_folder, endpoint, kill[0] if kill else None))
