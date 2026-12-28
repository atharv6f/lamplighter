"""Takes the text of an artifact out of what a helper answers you. Pure.

A small model may write the new board or slide in its answer too, as JSON or
HTML. That is for `change` and says nothing to you.
"""

import re

# Where such a text begins, with the fence before it if there is one. By the first
# character of the part as it is written, since a document's own text is plain words,
# and a line of code in an answer about one is meant for you.
_BEGINS = {
    "{": re.compile(r"(?:```\w*\s*)?[{\[]\s*[\"{\[]"),
    "<": re.compile(r"```\w*\s*<|^\s*<[!a-z][^<>\n]*>", re.IGNORECASE | re.MULTILINE),
}


def without_artifact_text(words: str, written: str) -> str:
    """Give an answer up to where it goes on with a new text of the part.

    `written` is the part as its form writes it. What comes after such a text
    goes too: an answer is a line or two, and what counts comes first.
    """
    begins = _BEGINS.get(written.lstrip()[:1])
    found = None if begins is None else begins.search(words)
    if found is None:
        return words
    before = words[: found.start()].rstrip()
    # "Here is the new board:" says nothing with the board gone.
    return before.rpartition("\n")[0].rstrip() if before.endswith(":") else before
