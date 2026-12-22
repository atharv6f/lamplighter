"""What the capability `secrets` works on: the Keychain, scrubber and held secrets."""

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from lamplighter.adapters.heartbeat_ping import PING_NAME
from lamplighter.adapters.redacting import Redaction
from lamplighter.app.link.own_parts import WireSources
from lamplighter.app.model_keys import KeyChecks
from lamplighter.app.secret_change import SECRET_NAMES
from lamplighter.app.telegram_pair import TOKEN_NAME
from lamplighter.core import Held
from lamplighter.ports import Failure, KeyCheck, Secret, SecretStore
from lamplighter.ports.owner_records import Secret as SecretRecord

_log = logging.getLogger(__name__)


@dataclass(frozen=True)
class SecretsParts:
    """The Keychain, the scrubber, the held secrets, what was last found, and the store.

    `keychain` is the store the service read its secrets from, and
    `redaction` the scrubber every store and log line was built with.
    `held` maps a secret's name to the holder its readers read it from;
    a secret read at each use, as the git token is, has none. `found`
    is each secret as the service last knew it, by name, in the order
    the product lists them; `secret.took` replaces one. `folder` is the
    store's folder, which a scan reads. `checks` asks a model provider
    whether it takes a key, by the key's name.
    """

    keychain: SecretStore
    redaction: Redaction
    held: Mapping[str, Held[Secret | None]]
    found: dict[str, SecretRecord]
    folder: Path
    checks: Mapping[str, KeyCheck]


def wire_secrets(sources: WireSources) -> SecretsParts | None:
    """Build the secrets' parts in the service; the reader has none.

    A secret the service holds is set when it got one at its start. One
    it holds none of, as the key on a copy with no paid model, which reads
    it only when a model needs it, is looked for in the Keychain, as the
    git token is, which is read at each push. A value found there is told
    to the scrubber, so a scan looks for it too, but is not held: what
    reads it reads it as before. None of them has been checked yet. The
    reader holds no secret and no scrubber, so it lists none.
    """
    service = sources.service
    if service is None:
        return None
    parts = service.parts
    held = {
        **parts.held.keys,
        TOKEN_NAME: parts.held.bot_token,
        PING_NAME: parts.held.ping_url,
    }
    found: dict[str, SecretRecord] = {}
    for name in SECRET_NAMES:
        holder = held.get(name)
        is_set = (holder is not None and holder.get() is not None) or _in_keychain(
            parts.secrets, parts.redaction, name
        )
        found[name] = SecretRecord(name=name, set=is_set)
    checks = sources.built.find(KeyChecks)
    return SecretsParts(
        keychain=parts.secrets,
        redaction=parts.redaction,
        held=held,
        found=found,
        folder=sources.folder,
        checks={} if checks is None else checks.by_provider,
    )


def _in_keychain(keychain: SecretStore, redaction: Redaction, name: str) -> bool:
    # Whether it is there. The scrubber is told the value, so a scan can
    # find it; nothing else keeps it.
    read = keychain.get(name)
    if isinstance(read, Failure):
        _log.info("The secret %s is not set: %s", name, read.message)
        return False
    redaction.add(read)
    return True
