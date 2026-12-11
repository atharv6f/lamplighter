"""The hash of an act's arguments, which tells a repeat of an act from another act.

A client sends an act again under the same request id when it got no
answer. The service gives the first result again only when the hash is the
same, and refuses a different act that reuses the id.
"""

import hashlib

from lamplighter.ports.json_text import canonical_json
from lamplighter.ports.json_value import JsonObject

# Left out: the request's own id, the confirmation of a challenge, and a
# question's proof. A repeat may carry a confirmation or a proof that the
# first try did not, and it is still the same act. Only `question.answer`
# has a proof of its own beside `confirm`.
_LEFT_OUT = frozenset({"request_id", "confirm", "proof"})


def request_hash(call: str, params: JsonObject) -> str:
    """Give the SHA-256, in hex, of the call's name and its params.

    `params` is the call's record as the wire writes it, so two requests
    that say the same thing in different ways, such as a field left out and
    the same field sent as its default, give one hash. No act's params hold
    a float or a key of their own, which the canonical form refuses, and
    the socket refuses text with no UTF-8 form before any call is read.
    """
    kept = {name: value for name, value in params.items() if name not in _LEFT_OUT}
    return hashlib.sha256(canonical_json([call, kept]).encode("utf-8")).hexdigest()
