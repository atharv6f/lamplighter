"""Finds the certificate that signs the app, where two may have the same name."""

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from cryptography import x509
from cryptography.hazmat.primitives import hashes

ADHOC = "-"
# A line of `security find-identity`: its fingerprint, then its name.
_LISTED = re.compile(r'^ *\d+\) ([0-9A-F]{40}) "(.+)"$', re.MULTILINE)
_TEAM = re.compile(r"\((\w{10})\)$")
_DEVELOPER_ID = "Developer ID Application: "

type Run = Callable[..., str]


@dataclass(frozen=True)
class Signer:
    """Who signs: what `codesign` is told, and the team Apple gave, if it did."""

    identity: str
    team: str | None


def find_signer(asked: str, run: Run) -> Signer:
    """Give the certificate with this name or fingerprint, for `codesign` to use.

    A Developer ID is renewed under the same name, and `codesign` refuses a name
    that two certificates have. So it is told the fingerprint of the one that
    lasts longest. Raises SystemExit when no valid certificate fits.
    """
    if asked == ADHOC:
        return Signer(ADHOC, None)
    listed = _LISTED.findall(
        run("security", "find-identity", "-v", "-p", "codesigning")
    )
    fitting = {mark: name for mark, name in listed if asked in (mark, name)}
    if not fitting:
        raise SystemExit(f"This Mac has no valid certificate {asked} to sign with.")
    ends = _ends(next(iter(fitting.values())), run)
    newest = max(fitting, key=lambda mark: ends[mark])
    return Signer(newest, _team_of(fitting[newest]))


def _ends(name: str, run: Run) -> dict[str, datetime]:
    """Give when each certificate with this name ends, by its fingerprint."""
    texts = run("security", "find-certificate", "-a", "-c", name, "-p")
    return {
        # Apple's tools name a certificate by this fingerprint. Nothing is proved
        # with it here.
        found.fingerprint(hashes.SHA1()).hex().upper(): found.not_valid_after_utc
        for found in x509.load_pem_x509_certificates(texts.encode())
    }


def _team_of(name: str) -> str | None:
    """Give the team in a Developer ID's name, or None for any other certificate.

    Only Apple gives teams. A certificate made on one Mac has none.
    """
    found = _TEAM.search(name)
    return found[1] if found and name.startswith(_DEVELOPER_ID) else None
