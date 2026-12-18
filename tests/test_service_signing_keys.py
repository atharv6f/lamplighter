"""The service reads your keys at its start; its hello lists the proofs they allow."""

import asyncio
import base64
import dataclasses
import hashlib
from pathlib import Path

import pytest

from lamplighter.adapters import FakeProofs, JsonKeyFile, StoreKeyFolder
from lamplighter.adapters.owner_socket_client import OwnerSocketClient
from lamplighter.adapters.owner_socket_server import SOCKET_FILE
from lamplighter.adapters.sqlite import open_database
from lamplighter.adapters.store_key_folder import STORE_KEY_FOLDER
from lamplighter.app import service
from lamplighter.app.link.key_notices import enrolled_told
from lamplighter.app.link.tell import Told, notice_change
from lamplighter.app.main import act_store_on
from lamplighter.app.service import EXIT_STORE, run_service
from lamplighter.app.signing_keys import KeySources
from lamplighter.core.event_types import NOTICE_SAVED
from lamplighter.ports import EnrolledKey, Failure
from lamplighter.ports.owner_records import LinkHelloReturns, ProofKind
from tests.fake_clock import FakeClock
from tests.made_up_keys import OTHER_KEY, key_id
from tests.owner_link.greeted import HELLO
from tests.redaction_kit import NO_SECRETS
from tests.service_kit import Served, ended, served, stop_politely, until
from tests.test_service_run_config import every_event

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


def _key_notices(made: Served) -> list[tuple[object, object]]:
    return [
        (event.payload["notice_kind"], event.payload["about"])
        for event in every_event(made.folder)
        if event.type == NOTICE_SAVED
    ]


def test_a_start_tells_a_key_enrolled_and_drops_and_tells_one_that_left(
    short_tmp: Path,
) -> None:
    # A kill left KEY enrolled with no notice. OTHER_KEY, told enrolled
    # before, was taken out of the anchor while the service was off.
    made = _with_keys(served(short_tmp))
    _anchor(made)
    other = EnrolledKey(
        id=key_id(OTHER_KEY), public_key=OTHER_KEY, anchor="store", enrolled_at=AT
    )
    kept = (
        EnrolledKey(id=KEY_ID, public_key=KEY, anchor="store", enrolled_at=AT),
        other,
    )
    assert asyncio.run(JsonKeyFile(made.folder).write(kept)) is None
    _told_before(made, enrolled_told(other))
    assert _proofs_said(made) == ("signature",)
    assert _key_notices(made) == [
        ("key_enrolled", {"key": key_id(OTHER_KEY)}),
        ("key_removed", {"key": key_id(OTHER_KEY)}),
        ("key_enrolled", {"key": KEY_ID}),
    ]
    assert asyncio.run(JsonKeyFile(made.folder).read()) == kept[:1]
    # The next start owes nothing.
    again = _with_keys(served(short_tmp))
    assert _proofs_said(again) == ("signature",)
    assert len(_key_notices(again)) == 3


def _told_before(made: Served, told: Told) -> None:
    # A notice an earlier process saved, in the store before this start.
    connection = open_database(made.folder / "state.db", 5.0)
    assert not isinstance(connection, Failure), connection
    try:
        acts = act_store_on(connection, made.config, FakeClock(), NO_SECRETS)
        change = notice_change(told, "n-before", AT, False)
        assert not isinstance(asyncio.run(acts.save(None, change)), Failure)
    finally:
        connection.close()


def test_a_start_whose_keys_cannot_be_settled_ends_the_service(
    short_tmp: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A notice owed that the store cannot save: the service stops before a
    # client could take a yes with proofs that are not settled.
    made = _with_keys(served(short_tmp))
    broken = Failure(kind="fatal", effect="none", message="made-up", source="test")

    async def unsettled(*_: object) -> Failure:
        return broken

    monkeypatch.setattr(service, "keys_settled", unsettled)

    async def scene() -> int:
        return await ended(asyncio.ensure_future(run_service(made.config, made.parts)))

    assert asyncio.run(scene()) == EXIT_STORE
    assert not (made.folder / SOCKET_FILE).exists()
