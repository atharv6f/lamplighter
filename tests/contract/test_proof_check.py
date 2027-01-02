"""The promises of ProofCheck, against every check.

Each check comes with a way to make a good signature for it: the fake
takes a made-up one, and the real check a signature by a P-256 key made
for the test.
"""

import base64
from collections.abc import Callable
from dataclasses import dataclass

import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import (
    decode_dss_signature,
    encode_dss_signature,
)
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from lamplighter.adapters import EcdsaProofs, FakeProofs, made_up_signature
from lamplighter.ports import ProofCheck

TEXT = "Lamplighter confirmation\nch-1\nsession.set_mode\nab12\n2026-12-11T05:00:00Z"
# The order of the P-256 curve's group, for a signature with s flipped.
_ORDER = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551


@dataclass(frozen=True)
class Signer:
    """A key a check takes, and a way to sign with it."""

    public_key: str
    sign: Callable[[str], str]


@dataclass(frozen=True)
class CheckUnderTest:
    """One check, its key, and another key it was not made with."""

    check: ProofCheck
    key: Signer
    other: Signer


def _fake_signer(name: bytes) -> Signer:
    key = base64.b64encode(name).decode("ascii")
    return Signer(key, lambda text: made_up_signature(key, text))


def _chip_like_signer() -> Signer:
    # A P-256 key in the forms the Mac app sends: the uncompressed point,
    # and DER signatures, each in base64.
    kept_here = ec.generate_private_key(ec.SECP256R1())
    point = kept_here.public_key().public_bytes(
        Encoding.X962, PublicFormat.UncompressedPoint
    )

    def sign(text: str) -> str:
        der = kept_here.sign(text.encode("utf-8"), ec.ECDSA(hashes.SHA256()))
        return base64.b64encode(der).decode("ascii")

    return Signer(base64.b64encode(point).decode("ascii"), sign)


@pytest.fixture(params=["fake", "ecdsa"])
def under_test(request: pytest.FixtureRequest) -> CheckUnderTest:
    if request.param == "fake":
        key = _fake_signer(b"made-up public key 7f3a")
        return CheckUnderTest(FakeProofs(key.public_key), key, _fake_signer(b"91c0"))
    return CheckUnderTest(EcdsaProofs(), _chip_like_signer(), _chip_like_signer())


def test_a_good_signature_over_the_text_is_taken(under_test: CheckUnderTest) -> None:
    key = under_test.key
    assert under_test.check.signed(key.public_key, key.sign(TEXT), TEXT) is True


def test_a_text_with_other_bytes_is_not_signed(under_test: CheckUnderTest) -> None:
    key = under_test.key
    assert not under_test.check.signed(key.public_key, key.sign(TEXT), TEXT + " ")


def _bad_values(under_test: CheckUnderTest) -> dict[str, tuple[str, str, str]]:
    key, other = under_test.key, under_test.other
    good = key.sign(TEXT)
    return {
        "a signature over another text": (key.public_key, key.sign("other"), TEXT),
        "another key's signature": (key.public_key, other.sign(TEXT), TEXT),
        "the signature checked against another key": (other.public_key, good, TEXT),
        "a signature that is not base64": (key.public_key, "not base64 !", TEXT),
        "an empty signature": (key.public_key, "", TEXT),
        "an empty key": ("", good, TEXT),
        "a key that is not base64": ("%%%", good, TEXT),
        "a key with no padding": (key.public_key.rstrip("="), good, TEXT),
        "a key that is not text": ("ké", good, TEXT),
    }


_BAD_NAMES = (
    "a signature over another text",
    "another key's signature",
    "the signature checked against another key",
    "a signature that is not base64",
    "an empty signature",
    "an empty key",
    "a key that is not base64",
    "a key with no padding",
    "a key that is not text",
)


@pytest.mark.parametrize("name", _BAD_NAMES)
def test_a_signature_that_is_not_good_is_refused_without_raising(
    under_test: CheckUnderTest, name: str
) -> None:
    values = _bad_values(under_test)[name]
    assert under_test.check.signed(*values) is False


def test_the_same_values_give_the_same_answer(under_test: CheckUnderTest) -> None:
    key = under_test.key
    signature = key.sign(TEXT)
    check = under_test.check
    assert check.signed(key.public_key, signature, TEXT) == check.signed(
        key.public_key, signature, TEXT
    )


def test_the_fake_takes_its_key_s_made_up_signature_only() -> None:
    key = _fake_signer(b"made-up public key 7f3a")
    assert FakeProofs(key.public_key).signed(key.public_key, key.sign(TEXT), TEXT)
    assert not EcdsaProofs().signed(key.public_key, key.sign(TEXT), TEXT)


def _point_and_der(signer: Signer) -> tuple[bytes, bytes]:
    point = base64.b64decode(signer.public_key)
    return point, base64.b64decode(signer.sign(TEXT))


def _b64(value: bytes) -> str:
    return base64.b64encode(value).decode("ascii")


def test_the_real_check_takes_only_the_uncompressed_point() -> None:
    signer = _chip_like_signer()
    point, der = _point_and_der(signer)
    # The same key as a compressed point: 33 bytes, x and the sign of y.
    compressed = bytes([2 + point[-1] % 2]) + point[1:33]
    assert EcdsaProofs().signed(_b64(point), _b64(der), TEXT)
    assert not EcdsaProofs().signed(_b64(compressed), _b64(der), TEXT)


def test_the_real_check_refuses_a_point_off_the_curve() -> None:
    signer = _chip_like_signer()
    point, der = _point_and_der(signer)
    off_curve = point[:-1] + bytes([point[-1] ^ 1])
    assert not EcdsaProofs().signed(_b64(off_curve), _b64(der), TEXT)


def test_the_real_check_takes_only_a_der_signature() -> None:
    signer = _chip_like_signer()
    point, der = _point_and_der(signer)
    r, s = decode_dss_signature(der)
    raw = r.to_bytes(32, "big") + s.to_bytes(32, "big")
    assert not EcdsaProofs().signed(_b64(point), _b64(raw), TEXT)
    assert not EcdsaProofs().signed(_b64(point), _b64(der + b"\x00"), TEXT)


def test_the_real_check_takes_the_other_s_of_a_signature() -> None:
    # ECDSA lets anyone turn a good signature into a second good one by
    # flipping s. Nothing here uses a signature as a name, so both stand.
    signer = _chip_like_signer()
    point, der = _point_and_der(signer)
    r, s = decode_dss_signature(der)
    flipped = encode_dss_signature(r, _ORDER - s)
    assert EcdsaProofs().signed(_b64(point), _b64(flipped), TEXT)
