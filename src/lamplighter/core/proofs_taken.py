"""The kinds of proof a strong yes is taken with now, and the check of a signature.

Until a key is anchored, a yes is confirmed by what macOS asked you for,
or, for a question, by its code. Once the anchor holds a key, only a
signature is taken. The anchor decides that, not the service's own list
of enrolled keys: the anchor only root can write, while the list sits in
your store's folder, where a program running as you could delete it to
take the service back to the weaker proofs. A signature counts only from
a key that is both anchored and enrolled, since only an enrolled key has
shown it can sign.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field

from lamplighter.core.authentication import level_now
from lamplighter.ports.inbound import SavedProof
from lamplighter.ports.owner_records import Authentication, ConfirmLevel, ProofKind
from lamplighter.ports.proof_check import ProofCheck

# Before a key is anchored, for a question: macOS asked you to show you
# are there, or the question's code.
PROOFS_WITHOUT_A_KEY: tuple[ProofKind, ...] = ("presence", "code")
# Before a key is anchored, for an act: the code is a question's own.
ACT_PROOFS_WITHOUT_A_KEY: tuple[ProofKind, ...] = ("presence",)
SIGNATURE_ONLY: tuple[ProofKind, ...] = ("signature",)


@dataclass(frozen=True)
class ProofsNow:
    """What a strong yes is taken with now, from the anchor and key file as last read.

    `anchored` says the anchor holds a key. `keys` gives the public key of
    each enrolled key that is anchored, by the key's id. `check` checks a
    signature; with none, no signature is good. `asked_at` is your setting for
    when a yes takes a proof at all.
    """

    anchored: bool = False
    keys: Mapping[str, str] = field(default_factory=dict[str, str])
    check: ProofCheck | None = None
    asked_at: Authentication = "sensitive"

    @property
    def for_questions(self) -> tuple[ProofKind, ...]:
        """Give the kinds of proof a yes to a strong question is taken with."""
        return SIGNATURE_ONLY if self.anchored else PROOFS_WITHOUT_A_KEY

    @property
    def for_acts(self) -> tuple[ProofKind, ...]:
        """Give the kinds of proof a strong act's challenge takes."""
        return SIGNATURE_ONLY if self.anchored else ACT_PROOFS_WITHOUT_A_KEY

    def level(self, level: ConfirmLevel) -> ConfirmLevel:
        """Give the level a yes takes under your setting, from the code's own."""
        return level_now(level, self.asked_at)

    def signed(self, key_id: str, signature: str, text: str) -> bool:
        """Say whether an enrolled, anchored key made this signature over `text`."""
        public_key = self.keys.get(key_id)
        if public_key is None or self.check is None:
            return False
        return self.check.signed(public_key, signature, text)


NO_KEY = ProofsNow()


def no_key() -> ProofsNow:
    """Give the proofs of a service where no key can be anchored, such as a test's."""
    return NO_KEY


def saved_proof_holds(proofs: ProofsNow, proof: SavedProof, text: str) -> bool:
    """Say whether a saved yes's proof is one taken now, and good for `text`.

    `text` is what a signature must be over, which the caller writes from
    what is being confirmed. Any other kind of proof was checked when it
    was taken: here it need only be of a kind taken now.
    """
    if proof.kind not in proofs.for_questions:
        return False
    if proof.kind != "signature":
        return True
    key, signature = proof.key, proof.signature
    if key is None or signature is None or proof.signed_text != text:
        return False
    return proofs.signed(key, signature, text)
