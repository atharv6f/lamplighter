"""The capability `signed_confirmation`: your keys, and setting one up or out.

A key is set up in two acts. `key.offer` opens a try: a text the new key
must sign, which shows the app really holds it. `key.enroll` takes the
signature, looks at the anchor, and enrols the key only when the anchor
holds it and it signed its own try. `key.took` looks at the anchor again
after you changed it, and drops each key that left it.

Each act that enrols or drops a key writes the key file first, then
saves its notices with the request, so the stream sends every open
strong question again with the proofs taken now. A key put in the
anchor and not yet enrolled makes the service take a signature alone
with no notice, so its open questions are not sent again: the app
enrols a key right after putting it there, and that enrolment's notice
sends them. `key.list` gives the keys as the service takes them, and
reads nothing from disk.
"""

from collections.abc import Mapping

from lamplighter.app.link.act_runner import ActRow, Plan, Saved, Unchanged, Written
from lamplighter.app.link.context import LinkContext, ReadHandler
from lamplighter.app.link.enrolments import Offered
from lamplighter.app.link.key_notices import (
    enrolled_told,
    notices_change,
    removed_told,
)
from lamplighter.app.link.tell import Told
from lamplighter.app.link.wire_signed_confirmation import KeyParts
from lamplighter.app.signing_keys import KeysRead
from lamplighter.ports import EnrolledKey, Failure, key_id_of, utc_text
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import (
    KeyAnchor,
    KeyEnrollParams,
    KeyEnrollReturns,
    KeyListParams,
    KeyListReturns,
    KeyOfferParams,
    KeyOfferReturns,
    KeyTookParams,
    KeyTookReturns,
    SigningKey,
)

# The one kind of key the Mac's security chip makes.
ALGORITHM = "p256_sha256"
NOT_A_KEY = "That is not a key the Mac's security chip makes."
TRY_GONE = "That try has ended. Offer the key again."
NOT_ANCHORED = "That key is not in the anchor yet. Run the command that puts it there."
NOT_SIGNED = "The key did not sign its try. Offer the key again."


async def key_list(
    context: LinkContext, params: KeyListParams
) -> KeyListReturns | Failure:
    """Give the enrolled keys, the anchor this service takes, and the proofs taken now.

    The reader takes no key, so it gives none and no anchor.
    """
    del params
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    parts = context.own.find(KeyParts)
    if parts is None:
        proofs = context.proofs().for_questions
        return KeyListReturns(keys=(), anchors=(), proofs=proofs, at_pos=at_pos)
    signing = parts.signing
    return KeyListReturns(
        keys=tuple(signing_key(key) for key in signing.enrolled),
        anchors=(signing.anchor,),
        proofs=signing.proofs().for_questions,
        at_pos=at_pos,
    )


async def key_offer(
    context: LinkContext, params: KeyOfferParams, client: str
) -> Unchanged | Refusal:
    """Open a try for the key: a text it must sign. Nothing is enrolled or saved.

    A repeat gives the first try again. After a kill that try is gone,
    and its key is offered again.
    """
    del client
    key_id = key_id_of(params.public_key)
    if key_id is None:
        return refusal("bad_request", NOT_A_KEY)
    parts = context.own.get(KeyParts)
    enrolment = parts.enrolments.offer(
        params.public_key, key_id, parts.new_id(), context.clock.now()
    )
    return Unchanged(KeyOfferReturns(enrolment=enrolment, at_pos=0))


async def key_enroll(
    context: LinkContext, params: KeyEnrollParams, client: str
) -> Plan | Refusal | Failure:
    """Plan to enrol the key of an open try, which the anchor holds and which signed it.

    The checks come in this order: the try is open, the anchor holds its
    key, the key signed the try's text. A refused check leaves the try
    open and changes nothing the service takes. The plan writes the key
    file with the key, and saves its notice; keys that left the anchor
    are dropped with theirs.
    """
    del client
    parts = context.own.get(KeyParts)
    now = context.clock.now()
    offered = parts.enrolments.open(params.enrolment, now)
    if offered is None:
        return refusal("challenge_gone", TRY_GONE)
    read = await parts.signing.look()
    # A key just put in the anchor is taken at once, even when its
    # enrolment is refused below.
    parts.signing.tighten(read)
    if isinstance(read.kept, Failure):
        return read.kept
    # An anchor read only in part may hide an enrolled key, which a key
    # file written from it would lose, so it enrols nothing.
    if not read.checked or offered.public_key not in read.anchored:
        return refusal("not_anchored", " ".join((NOT_ANCHORED, *read.problems)))
    signed = offered.enrolment.sign
    if not parts.signing.check.signed(offered.public_key, params.signature, signed):
        return refusal("proof_refused", NOT_SIGNED)
    parts.enrolments.close(offered)
    key = _enrolled_now(read, offered, utc_text(now), parts.signing.anchor)
    enrolled = (*(each for each in read.enrolled if each.id != key.id), key)
    told = [*_dropped(read, parts), *_newly(read, key)]

    async def write() -> Saved | Failure:
        failed = await parts.signing.keep(read, enrolled)
        if failed is not None:
            return failed
        result = KeyEnrollReturns(key=signing_key(key), at_pos=0)
        return Saved(notices_change(told, parts.new_id, utc_text(now)), result)

    return Plan(way=Written(write), state="")


async def key_took(
    context: LinkContext, params: KeyTookParams, client: str
) -> Plan | Failure:
    """Plan to take the anchor as it is now, each key that left it dropped and told.

    When the last key goes, a strong yes takes your presence again: the
    anchor decides, so going back is possible only through it. An anchor
    that could not be checked drops nothing, and a strong yes takes a
    signature alone until it reads cleanly.
    """
    del params, client
    parts = context.own.get(KeyParts)
    signing = parts.signing
    read = await signing.look()
    if isinstance(read.kept, Failure):
        return read.kept
    told = _dropped(read, parts)
    at = utc_text(context.clock.now())

    async def write() -> Saved | Failure:
        if read.gone:
            failed = await signing.keep(read, read.enrolled)
            if failed is not None:
                return failed
        else:
            signing.take(read, read.enrolled)
        result = KeyTookReturns(
            keys=tuple(signing_key(key) for key in signing.enrolled),
            proofs=signing.proofs().for_questions,
            at_pos=0,
        )
        return Saved(notices_change(told, parts.new_id, at), result)

    return Plan(way=Written(write), state="")


def signing_key(key: EnrolledKey) -> SigningKey:
    """Give an enrolled key as the link shows it."""
    return SigningKey(
        id=key.id,
        public_key=key.public_key,
        algorithm=ALGORITHM,
        anchor=key.anchor,
        enrolled_at=key.enrolled_at,
        last_used_at=key.last_used_at,
        uses=key.uses,
    )


def _enrolled_now(
    read: KeysRead, offered: Offered, at: str, anchor: KeyAnchor
) -> EnrolledKey:
    # A key enrolled already keeps its enrolment and its uses.
    for key in read.enrolled:
        if key.public_key == offered.public_key:
            return key
    return EnrolledKey(
        id=offered.enrolment.key,
        public_key=offered.public_key,
        anchor=anchor,
        enrolled_at=at,
    )


def _newly(read: KeysRead, key: EnrolledKey) -> list[Told]:
    # Only a key not enrolled before is told enrolled.
    return [] if key in read.enrolled else [enrolled_told(key)]


def _dropped(read: KeysRead, parts: KeyParts) -> list[Told]:
    # Each enrolled key no longer in the anchor, and each key that was in
    # the anchor when it was last taken and has left it since. The second
    # kind was never enrolled, but it made the service take only a
    # signature, so its leaving changes the proofs taken too. An anchor
    # that could not be checked drops nothing.
    if not read.checked:
        return []
    told = [removed_told(key.id, key.enrolled_at) for key in read.gone]
    gone = {key.public_key for key in read.gone}
    for public_key in parts.signing.anchored:
        key_id = key_id_of(public_key)
        if public_key not in read.anchored and public_key not in gone and key_id:
            told.append(removed_told(key_id, None))
    return told


READS: Mapping[str, ReadHandler] = {"key.list": key_list}

ACTS: Mapping[str, ActRow] = {
    "key.offer": ActRow(handler=key_offer),
    "key.enroll": ActRow(handler=key_enroll),
    "key.took": ActRow(handler=key_took),
}
