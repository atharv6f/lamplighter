"""A proof check that takes no signature. A ProofCheck until a real one ships."""


class NoSignatures:
    """Says no to every signature. Satisfies ProofCheck.

    While it is the check in use, no key can be enrolled, because enrolling
    one needs a good signature. So the service never offers to take a
    signature, and a strong yes is confirmed by what macOS asked for, or
    by the code of a question.
    """

    def signed(self, public_key: str, signature: str, text: str) -> bool:
        """Say no, whatever the key, the signature and the text."""
        del public_key, signature, text
        return False
