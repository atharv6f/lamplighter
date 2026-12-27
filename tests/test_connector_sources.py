"""The connector calls' sources: a broker of your folder as it is at each read."""

import asyncio
from pathlib import Path

from lamplighter.adapters import FakeSecrets
from lamplighter.app.connector_file import mapping_path
from lamplighter.app.connector_limits import connector_limits
from lamplighter.app.main import connector_sources
from lamplighter.ports import Failure
from tests.test_chat_connectors import with_folders
from tests.test_connector_file import HTTP_FILE


def test_each_broker_knows_the_folder_as_it_is_then(tmp_path: Path) -> None:
    config = with_folders(tmp_path, None)
    sources = connector_sources(config, FakeSecrets({}), lambda secret: None)
    assert sources.limits == connector_limits(config)

    async def ends() -> tuple[object, object]:
        async with sources.brokers() as broker:
            return await broker.saved_sign_in("notes"), await broker.saved_sign_in(
                "mail"
            )

    notes, mail = asyncio.run(ends())
    # A server of the folder with no sign-in saved needs you; one with no
    # file is not known at all.
    assert isinstance(notes, Failure) and notes.kind == "needs_user"
    assert isinstance(mail, Failure) and mail.kind != "needs_user"
    # A file added after the sources were built is known to the next broker.
    mapping_path(config.context.own_dir, "mail").write_text(
        HTTP_FILE.replace("notes", "mail")
    )
    _, mail = asyncio.run(ends())
    assert isinstance(mail, Failure) and mail.kind == "needs_user"
