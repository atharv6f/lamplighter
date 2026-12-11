"""Made-up signatures that tests can make. A ProofCheck for tests."""

import base64
import hashlib


def made_up_signature(public_key: str, text: str) -> str:
    """Give the made-up signature that `FakeProofs` takes for this key and text.

    It is a hash anyone can work out, so it proves nothing. It only lets a
    test make a signature that is good, and one that is good for another
    text, without a real key.
    """
    digest = hashlib.sha256(f"{public_key}\n{text}".encode()).digest()
    return base64.b64encode(digest).decode("ascii")


class FakeProofs:
    """Takes the made-up signature of one key. Satisfies ProofCheck."""

    def __init__(self, public_key: str) -> None:
        """Take signatures by `public_key` only."""
        self._public_key = public_key

    def signed(self, public_key: str, signature: str, text: str) -> bool:
        """Say whether this is the made-up signature of the key over `text`."""
        return public_key == self._public_key and signature == made_up_signature(
            public_key, text
        )
