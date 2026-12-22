"""The rule for a name you give a session or a folder."""

import unicodedata

# The longest name a session or a folder may have. A list shows a name
# on one line, so a longer one is a mistake, not a name.
NAME_CHARS = 200


def name_given(typed: str) -> str | None:
    """Give the name as it is saved, or None when it is no name.

    Spaces around it are dropped. A name with nothing left, one longer than
    `NAME_CHARS`, or one holding a control character such as a line break,
    which a list could not show on its line, is no name.
    """
    name = typed.strip()
    if not name or len(name) > NAME_CHARS:
        return None
    if any(unicodedata.category(char) == "Cc" for char in name):
        return None
    return name


def name_refused_because() -> str:
    """Say what a name must be, for a refusal of one that is not."""
    return (
        f"A name has 1 to {NAME_CHARS} characters, on one line,"
        " not counting spaces around it."
    )
