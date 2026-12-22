"""Your own service takes keys only from root's folder; a trial copy from its store."""

import asyncio
import base64
import dataclasses
import hashlib
from pathlib import Path

from lamplighter.adapters import (
    ADMIN_KEY_FOLDER,
    AdminKeyFolder,
    EcdsaProofs,
    FakeSecrets,
    JsonKeyFile,
    StoreKeyFolder,
)
from lamplighter.adapters.json_key_file import KEY_FILE
from lamplighter.adapters.store_key_folder import STORE_KEY_FOLDER
from lamplighter.app.config import Config, Instance
from lamplighter.app.main import service_parts
from lamplighter.app.model_keys import held_keys
from lamplighter.app.signing_keys import KeySources
from lamplighter.ports import AnchoredKeys
from tests.fake_clock import FakeClock
from tests.no_reader import no_reader
from tests.redaction_kit import NO_SECRETS
from tests.service_kit import place_of, service_config

# A made-up key in the anchor's form: the form byte, then 64 made-up bytes.
KEY = base64.b64encode(b"\x04" + bytes(range(64))).decode("ascii")
KEY_ID = hashlib.sha256(base64.b64decode(KEY)).hexdigest()


def _signing(folder: Path, instance: Instance) -> tuple[Config, KeySources]:
    config = service_config(folder)
    service = dataclasses.replace(config.service, instance=instance)
    config = dataclasses.replace(config, service=service)
    Path(config.store.dir).mkdir(parents=True, exist_ok=True)
    parts = service_parts(
        config,
        place_of(config),
        held_keys(),
        FakeSecrets({}),
        None,
        None,
        NO_SECRETS,
        FakeClock(),
        no_reader,
    )
    assert parts.signing is not None
    return config, parts.signing


def test_your_own_service_reads_keys_from_the_folder_only_root_can_write(
    tmp_path: Path,
) -> None:
    config, signing = _signing(tmp_path, "main")
    anchor = signing.anchor
    # Built with no folder named: it reads the one root's commands write.
    assert isinstance(anchor, AdminKeyFolder) and anchor.kind == "admin_file"
    assert Path("/private/etc/lamplighter/keys") == ADMIN_KEY_FOLDER
    assert isinstance(signing.check, EcdsaProofs)
    assert isinstance(signing.key_file, JsonKeyFile)
    assert asyncio.run(signing.key_file.write(())) is None
    assert (Path(config.store.dir) / KEY_FILE).exists()


def test_a_trial_copy_reads_keys_from_a_folder_in_its_store(tmp_path: Path) -> None:
    config, signing = _signing(tmp_path, "trial")
    anchor = signing.anchor
    assert isinstance(anchor, StoreKeyFolder) and anchor.kind == "store"
    folder = Path(config.store.dir) / STORE_KEY_FOLDER
    folder.mkdir()
    (folder / KEY_ID).write_text(KEY + "\n")
    assert asyncio.run(anchor.read()) == AnchoredKeys((KEY,))
    assert isinstance(signing.check, EcdsaProofs)
