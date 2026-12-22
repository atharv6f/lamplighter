"""The random words of a browser sign-in, and the proof that ties its two steps.

PKCE (RFC 7636): the browser's address carries the hash of a random word, and
the code that comes back is good only with the word itself.
"""

import base64
import hashlib
from collections.abc import Callable


def random_word(entropy: Callable[[int], bytes]) -> str:
    """Give a word nobody can guess. `entropy(n)` gives n random bytes."""
    return _base64url(entropy(32))


def challenge(verifier: str) -> str:
    """Give the S256 hash of the word, which is all the browser's address shows."""
    return _base64url(hashlib.sha256(verifier.encode("ascii")).digest())


def _base64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")
