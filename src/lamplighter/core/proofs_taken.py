"""The kinds of proof a yes to a strong question is taken with now."""

from lamplighter.ports.owner_records import ProofKind

# Until you enroll a key on this Mac: macOS asked you to show you are
# there, or the question's code. A signature is taken only once a key it
# can be checked against is enrolled.
PROOFS_WITHOUT_A_KEY: tuple[ProofKind, ...] = ("presence", "code")
