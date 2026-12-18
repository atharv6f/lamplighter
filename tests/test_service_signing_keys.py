"""The service reads your keys at its start; its hello lists the proofs they allow."""

import asyncio
import base64
import dataclasses
import hashlib
from pathlib import Path

from lamplighter.adapters import FakeProofs, JsonKeyFile, StoreKeyFolder
from lamplighter.adapters.owner_socket_client import OwnerSocketClient
from lamplighter.adapters.owner_socket_server import SOCKET_FILE
from lamplighter.adapters.store_key_folder import STORE_KEY_FOLDER
from lamplighter.app.service import run_service
from lamplighter.app.signing_keys import KeySources
from lamplighter.ports import EnrolledKey
from lamplighter.ports.owner_records import LinkHelloReturns, ProofKind
from tests.owner_link.greeted import HELLO
from tests.service_kit import Served, ended, served, stop_politely, until

# A made-up key in the anchor's form: the form byte, then 64 made-up bytes.
KEY = base64.b64encode(b"\x04" + bytes(range(64))).decode("ascii")
KEY_ID = hashlib.sha256(base64.b64decode(KEY)).hexdigest()
AT = "2026-12-18T10:00:00.000Z"


def _with_keys(made: Served) -> Served:
    # The keys of the trial copy: its anchor is a folder in the store.
    sources = KeySources(
        StoreKeyFolder(made.folder), JsonKeyFile(made.folder), FakeProofs(KEY)
    )
    parts = dataclasses.replace(made.parts, signing=sources)
    return dataclasses.replace(made, parts=parts)


def _anchor(made: Served) -> None:
    folder = made.folder / STORE_KEY_FOLDER
    folder.mkdir()
    (folder / KEY_ID).write_text(KEY + "\n")


def _enrol(made: Served) -> None:
    key = EnrolledKey(id=KEY_ID, public_key=KEY, anchor="store", enrolled_at=AT)
    assert asyncio.run(JsonKeyFile(made.folder).write((key,))) is None


def _proofs_said(made: Served) -> tuple[ProofKind, ...]:
    async def scene() -> tuple[ProofKind, ...]:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        socket = made.folder / SOCKET_FILE
        await until(socket.exists, "open its socket")
        client = OwnerSocketClient(socket)
        hello = await client.hello(HELLO)
        assert isinstance(hello, LinkHelloReturns), hello
        await client.close()
        stop_politely()
        assert await ended(running) == 0
        return hello.proofs

    return asyncio.run(scene())


def test_with_no_key_anchored_a_yes_is_taken_with_presence_or_its_code(
    short_tmp: Path,
) -> None:
    made = _with_keys(served(short_tmp))
    assert _proofs_said(made) == ("presence", "code")


def test_with_a_key_enrolled_hello_lists_only_a_signature(short_tmp: Path) -> None:
    made = _with_keys(served(short_tmp))
    _anchor(made)
    _enrol(made)
    assert _proofs_said(made) == ("signature",)


def test_a_key_anchored_but_never_enrolled_still_takes_only_a_signature(
    short_tmp: Path,
) -> None:
    # The anchor decides, so a key file deleted from the store's folder
    # never takes the service back to the weaker proofs.
    made = _with_keys(served(short_tmp))
    _anchor(made)
    assert _proofs_said(made) == ("signature",)
