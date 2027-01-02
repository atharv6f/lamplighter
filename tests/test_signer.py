"""Which certificate signs the app, when a Mac holds several."""

from collections.abc import Callable
from datetime import UTC, datetime

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from scripts.pack.signer import Signer, find_signer

DEVELOPER = "Developer ID Application: Made Up (TEAM123456)"
DEVELOPMENT = "Apple Development: Made Up (PERSON1234)"


def certificate(name: str, ends: int) -> tuple[str, str, str]:
    """Make one that ends in this year: its fingerprint, its name and its text."""
    key = ec.generate_private_key(ec.SECP256R1())
    called = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])
    made = (
        x509.CertificateBuilder()
        .subject_name(called)
        .issuer_name(called)
        .public_key(key.public_key())
        .serial_number(ends)
        .not_valid_before(datetime(2026, 1, 1, tzinfo=UTC))
        .not_valid_after(datetime(ends, 2, 1, tzinfo=UTC))
        .sign(key, hashes.SHA256())
    )
    text = made.public_bytes(serialization.Encoding.PEM).decode()
    return made.fingerprint(hashes.SHA1()).hex().upper(), name, text


OLD, NEW = certificate(DEVELOPER, 2027), certificate(DEVELOPER, 2028)
OTHER = certificate(DEVELOPMENT, 2030)


def keychain(*held: tuple[str, str, str]) -> Callable[..., str]:
    """A Keychain that holds these, and answers as `security` does."""

    def run(*line: str) -> str:
        if line[:3] == ("security", "find-identity", "-v"):
            rows = [f'  {n}) {c[0]} "{c[1]}"' for n, c in enumerate(held, 1)]
            return "\n".join([*rows, f"     {len(held)} valid identities found\n"])
        assert line[:4] == ("security", "find-certificate", "-a", "-c")
        return "".join(text for _, name, text in held if line[4] in name)

    return run


@pytest.mark.parametrize("held", [(OLD, OTHER, NEW), (NEW, OTHER, OLD)])
def test_of_two_with_one_name_the_one_that_lasts_longest_signs(
    held: tuple[tuple[str, str, str], ...],
) -> None:
    found = find_signer(DEVELOPER, keychain(*held))
    assert found == Signer(NEW[0], "TEAM123456")


def test_a_fingerprint_names_one_alone() -> None:
    found = find_signer(OLD[0], keychain(OLD, OTHER, NEW))
    assert found == Signer(OLD[0], "TEAM123456")


def test_only_a_developer_id_has_a_team() -> None:
    own = certificate("Made on this Mac", 2028)
    for held in (OTHER, own):
        assert find_signer(held[1], keychain(held)) == Signer(held[0], None)
    assert find_signer("-", keychain()) == Signer("-", None)


def test_a_certificate_this_mac_does_not_hold_stops_it() -> None:
    with pytest.raises(SystemExit, match="no valid certificate"):
        find_signer(DEVELOPER, keychain(OTHER))
