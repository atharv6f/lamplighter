"""Small helpers for text."""


def initials(text):
    """Give the first letter of each word, in capitals."""
    return "".join(word[0].upper() for word in text.split())
