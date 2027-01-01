"""The name of a file that is made from an artifact."""

_MOST_NAME_CHARS = 100


def file_name(title: str, ending: str) -> str:
    """Give a file's name made from a title, with nothing in it that names a folder."""
    plain = "".join(
        letter if letter.isprintable() and letter not in '/\\:*?"<>|' else " "
        for letter in title
    )
    # A name that starts with a dot is a hidden file.
    name = " ".join(plain.split()).lstrip(". ")[:_MOST_NAME_CHARS].rstrip(". ")
    return (name or "Untitled") + ending
