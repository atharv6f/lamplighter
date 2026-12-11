"""The promises of ProofCheck, against every check."""

import base64

import pytest

from lamplighter.adapters import FakeProofs, NoSignatures, made_up_signature
from lamplighter.ports import ProofCheck

KEY = base64.b64encode(b"made-up public key 7f3a").decode("ascii")
OTHER_KEY = base64.b64encode(b"made-up public key 91c0").decode("ascii")
TEXT = "challenge-1\nsession.set_mode\nab12\n2026-12-11T05:00:00.000Z"


@pytest.fixture(params=["no_signatures", "fake"])
def check(request: pytest.FixtureRequest) -> ProofCheck:
    return NoSignatures() if request.param == "no_signatures" else FakeProofs(KEY)


BAD = {
    "a signature over another text": (KEY, made_up_signature(KEY, "other"), TEXT),
    "another key's signature": (OTHER_KEY, made_up_signature(OTHER_KEY, TEXT), TEXT),
    "a signature that is not base64": (KEY, "not base64 !", TEXT),
    "an empty signature": (KEY, "", TEXT),
    "an empty key": ("", made_up_signature("", TEXT), TEXT),
    "a key that is not base64": ("%%%", made_up_signature("%%%", TEXT), TEXT),
}


@pytest.mark.parametrize("values", BAD.values(), ids=BAD.keys())
def test_a_signature_that_is_not_good_is_refused_without_raising(
    check: ProofCheck, values: tuple[str, str, str]
) -> None:
    assert check.signed(*values) is False


def test_the_same_values_give_the_same_answer(check: ProofCheck) -> None:
    signature = made_up_signature(KEY, TEXT)
    assert check.signed(KEY, signature, TEXT) == check.signed(KEY, signature, TEXT)


def test_the_fake_takes_its_key_s_made_up_signature() -> None:
    assert FakeProofs(KEY).signed(KEY, made_up_signature(KEY, TEXT), TEXT)


def test_no_signatures_refuses_even_a_signature_the_fake_takes() -> None:
    assert not NoSignatures().signed(KEY, made_up_signature(KEY, TEXT), TEXT)
