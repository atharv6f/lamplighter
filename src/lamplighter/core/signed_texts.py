"""The texts a signing key signs: a yes to one act or question, or a key's own try.

Each text starts with a fixed line that names its kind, so the Mac app
can refuse to sign one kind where it asked for the other: a confirmation
only from the `sign` of a challenge or a question, a key's try only while
it sets the key up. The service always writes the whole text itself and
checks a signature against the text it wrote, so no client builds one.
The lines are joined by a newline, with none at the end.
"""

CONFIRMATION_LINE = "Lamplighter confirmation"
ENROLMENT_LINE = "Lamplighter key enrolment"


def act_text(challenge_id: str, call: str, args_hash: str, expires_at: str) -> str:
    """Give the text that confirms one act: its challenge, the act and its arguments."""
    return "\n".join((CONFIRMATION_LINE, challenge_id, call, args_hash, expires_at))


def question_text(question_id: str, shown: str, expires_at: str) -> str:
    """Give the text that says yes to one question, as it was shown."""
    return "\n".join((CONFIRMATION_LINE, question_id, "yes", shown, expires_at))


def enrolment_text(enrolment_id: str, key_id: str, expires_at: str) -> str:
    """Give the text a new key signs to show the app holds it: the try and the key."""
    return "\n".join((ENROLMENT_LINE, enrolment_id, key_id, expires_at))
