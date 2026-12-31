"""The apps a list offers to connect, as your accounts and your sign-ins stand.

What an account needs of you moves with what you did before: once you gave
a key for Gmail, Calendar can use it, for the same person. It is worked out
from the sign-ins already held, so a list reads the Keychain no more for it.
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
from lamplighter.app.link.account_files import ServerFiles
from lamplighter.app.link.wire_connectors import SignInFound
from lamplighter.ports import SignedInAs, SignIn, same_person
from lamplighter.ports.owner_records import OfferedConnector


def offered_accounts(
    servers: Sequence[ServerFiles],
    sign_ins: Mapping[str, SignInFound],
    limits: FileLimits,
) -> tuple[OfferedConnector, ...]:
    """Give each app on offer, with what one more account of it needs of you now."""
    return tuple(_offered(offer, servers, sign_ins, limits) for offer in OFFERS)


def _offered(
    offer: Offer,
    servers: Sequence[ServerFiles],
    sign_ins: Mapping[str, SignInFound],
    limits: FileLimits,
) -> OfferedConnector:
    sign_in = offered_file(offer, limits).sign_in
    needs = sign_in_needs(sign_in, client_known=False)
    return OfferedConnector(
        service=offer.service,
        title=offer.title,
        keys_of=_keys_of(offer.service, sign_in, servers, sign_ins),
        needs=needs,
        steps=set_up_steps(offer.service, sign_in, needs),
        again=set_up_steps(
            offer.service, sign_in, sign_in_needs(sign_in, client_known=True)
        ),
    )


def _keys_of(
    service: str,
    sign_in: SignIn,
    servers: Sequence[ServerFiles],
    sign_ins: Mapping[str, SignInFound],
) -> tuple[str, ...]:
    # A key works only for the person who made it. So one of somebody who has
    # an account of this app already is of no use to a new one.
    known = {
        who
        for files in servers
        if files.account.service == service
        and (who := _who(sign_ins, files.server)) is not None
    }
    found: list[str] = []
    for files in servers:
        who = _who(sign_ins, files.server)
        if (
            who is not None
            and not any(same_person(who, each) for each in known)
            and isinstance(files.mapping, MappingFile)
            and same_typed_client(sign_in, files.mapping.sign_in)
        ):
            # One key of each person is enough to choose from.
            known.add(who)
            found.append(files.server)
    return tuple(found)


def _who(sign_ins: Mapping[str, SignInFound], server: str) -> SignedInAs | None:
    held = sign_ins.get(server)
    return held.who if isinstance(held, SavedSignIn) else None
