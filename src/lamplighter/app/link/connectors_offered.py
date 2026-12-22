"""The accounts a list offers to connect, as your folder and your sign-ins stand.

What an account needs of you moves with what you did before: once you gave
a client for Gmail, Calendar needs none. It is worked out from the
sign-ins already held, so a list reads the Keychain no more for it.
"""

from collections.abc import Mapping, Sequence

from lamplighter.adapters.broker import SavedSignIn, same_typed_client
from lamplighter.app.connector_file import FileLimits, MappingFile
from lamplighter.app.connector_offers import (
    OFFERS,
    Offer,
    offered_file,
    set_up_steps,
    sign_in_needs,
)
from lamplighter.app.link.connector_shown import ServerFiles
from lamplighter.app.link.wire_connectors import SignInFound
from lamplighter.ports import SignIn
from lamplighter.ports.owner_records import OfferedConnector


def offered_accounts(
    servers: Sequence[ServerFiles],
    sign_ins: Mapping[str, SignInFound],
    limits: FileLimits,
) -> tuple[OfferedConnector, ...]:
    """Give each account on offer, with what it needs of you now."""
    added = {files.server: files.mapping for files in servers}
    signed_in = [
        mapping.sign_in
        for server, mapping in added.items()
        if isinstance(mapping, MappingFile)
        and isinstance(sign_ins.get(server), SavedSignIn)
    ]
    return tuple(_offered(offer, added, signed_in, limits) for offer in OFFERS)


def _offered(
    offer: Offer,
    added: Mapping[str, MappingFile | str],
    signed_in: Sequence[SignIn],
    limits: FileLimits,
) -> OfferedConnector:
    # Your own file decides once it is there, as you may have changed it.
    mapping = added.get(offer.server)
    if not isinstance(mapping, MappingFile):
        mapping = offered_file(offer, limits)
    sign_in = mapping.sign_in
    known = any(same_typed_client(sign_in, other) for other in signed_in)
    needs = sign_in_needs(sign_in, known)
    return OfferedConnector(
        server=offer.server,
        title=offer.title,
        about=offer.about,
        added=offer.server in added,
        needs=needs,
        steps=set_up_steps(offer.server, sign_in, needs),
    )
