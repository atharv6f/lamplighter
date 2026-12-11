"""The port that says whether a signature by a key is good for a text."""

from typing import Protocol


class ProofCheck(Protocol):
    """Checks a signature that a key you enrolled made over a text.

    Callers can rely on this:
    - `signed` gives True only when `signature` is a good signature by
      `public_key` over the UTF-8 bytes of `text`. The key and the signature
      are base64, in the form the key's kind uses.
    - Anything else gives False, and never raises: a value that is not
      base64, a key or a signature of another kind, a signature over
      another text, an empty value. What a client sends is never a bug.
    - It reads nothing outside the process and keeps nothing, so the same
      three values always give the same answer.
    """

    def signed(self, public_key: str, signature: str, text: str) -> bool:
        """Say whether `signature` is a good signature by `public_key` over `text`."""
        ...
