"""The real check of a signature by a key in the Mac's security chip. A ProofCheck.

The chip makes only one kind of key: ECDSA on the P-256 curve, signing a
SHA-256 hash. The Mac app sends the public key as the 65-byte point in
its uncompressed form (a 0x04 byte, then x and y), and each signature in
DER, both in base64. Those are the forms CryptoKit gives as
`x963Representation` and `derRepresentation`.
"""

import base64
import binascii

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec

# An uncompressed P-256 point: the form byte, then 32 bytes each of x and y.
_POINT_BYTES = 65
_UNCOMPRESSED = 0x04


class EcdsaProofs:
    """Checks ECDSA P-256 signatures over SHA-256. Satisfies ProofCheck."""

    def signed(self, public_key: str, signature: str, text: str) -> bool:
        """Say whether `signature` is a good signature by `public_key` over `text`."""
        key = _public_key(public_key)
        signed = _base64(signature)
        if key is None or not signed:
            return False
        try:
            key.verify(signed, text.encode("utf-8"), ec.ECDSA(hashes.SHA256()))
        except InvalidSignature:
            return False
        return True


def _public_key(value: str) -> ec.EllipticCurvePublicKey | None:
    # Only the one form the app sends is taken, so a key has one spelling
    # and one id. A point that is not on the curve is refused by the
    # library as it reads it.
    point = _base64(value)
    if len(point) != _POINT_BYTES or point[0] != _UNCOMPRESSED:
        return None
    try:
        return ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), point)
    except ValueError:
        return None


def _base64(value: str) -> bytes:
    # Empty for a value that is not strict base64, which nothing signed can be.
    try:
        return base64.b64decode(value, validate=True)
    except (binascii.Error, ValueError):
        return b""
