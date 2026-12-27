"""Finds a reply that says it changed something in a run that changed nothing. Pure.

A model can write "I've saved it to notes.md" and never call the tool. The
effect ledger is what proves that nothing was saved. Reading the reply only
decides whether that is worth telling you, so what you are told is true
even when the reading is wrong.

It reads for plain statements in English, such as "I created notes.md" or
"Saved to notes.md.", and stays quiet when it is not sure. So a reply it
says nothing about was not shown to be right.
"""

import re
from collections.abc import Iterator, Sequence

from lamplighter.core.artifact_tools import SAVING_ARTIFACT_TOOLS
from lamplighter.core.memory_tools import FORGET, REMEMBER
from lamplighter.core.run_view import RunView
from lamplighter.core.sub_run_kinds import READ_PAGES
from lamplighter.ports import Effect

# Tools that can change something and write no row for it: the memory tools
# save facts, an artifact keeps its own versions, and a page reader may fill in
# a form on a site.
_CHANGE_OUTSIDE_THE_LEDGER = SAVING_ARTIFACT_TOOLS | {REMEMBER, FORGET, READ_PAGES}

# What is not the model speaking of its own work: code, a quoted line, and
# words between quotation marks. No pattern here may start a match at every
# character of a long run, such as blank lines or a drawn rule: the service
# does nothing else while it reads a reply.
_CODE_BLOCK = re.compile(r"^(```|~~~).*?(^\1|\Z)", re.MULTILINE | re.DOTALL)
_QUOTED_LINE = re.compile(r"^[^\S\n]*>.*$", re.MULTILINE)
_QUOTED_WORDS = re.compile(r"\"[^\"\n]*\"|“[^”\n]*”")
# A letter written for you speaks as you, from its greeting on.
_LETTER = re.compile(
    r"^[^\w\n]*(hi|hello|hey|dear)\b[^\n]{0,40},\s*$.*", re.I | re.M | re.S
)
_SENTENCE_END = re.compile(r"(?<=[.!?:])\s+|\n+")
_LIST_MARK = re.compile(r"^\s*([-*•]|\d+[.)])\s")

# These mean a change wherever they are said of oneself.
_ALWAYS = "saved|deleted|renamed|scheduled|uploaded|installed|sent"
# These are said of an answer's own text too, as in "I've written a summary
# below", so they count only beside something outside the reply.
_WITH_A_THING = (
    "created|wrote|written|updated|edited|modified|added|appended|changed|removed"
    "|moved|copied|replaced|fixed|committed|pushed"
)
_SAID_OF_ITSELF = r"\bI(?:['’]ve| have)?(?: (?:just|now|also|already|successfully))* "
_I_ALWAYS = re.compile(rf"{_SAID_OF_ITSELF}(?:{_ALWAYS})\b", re.I)
_I_WITH_A_THING = re.compile(rf"{_SAID_OF_ITSELF}(?:{_WITH_A_THING})\b", re.I)
# "Saved to notes.md.": a sentence that starts with what was done, and is
# not a credit, as "Written by Sam" is.
_STARTS = re.compile(rf"^\W*(?:{_ALWAYS}|{_WITH_A_THING})\b(?! by\b)", re.I)
_PATH = re.compile(
    r"(?<![\w/.@-])(?:~?/)?(?:[\w.-]+/)*[\w-]{2,}\.[a-z][a-z0-9]{0,7}\b(?!/|\.\w|\()",
    re.I,
)
_THING = re.compile(
    r"\b(?:files?|folders?|director(?:y|ies)|calendar|repo(?:sitory)?|branch)\b", re.I
)
# A web address holds what looks like a path, and names nothing on this Mac.
_WEB_ADDRESS = re.compile(r"\bhttps?://\S+|\bwww\.\S+", re.I)
# Words that make it no claim about this run.
_NOT_THIS_RUN = re.compile(
    r"\b(?:if|once|when|after|until|unless|before|earlier|previously|yesterday"
    r"|last (?:time|week|month)|would|could|should|memor(?:y|ies|ized))\b",
    re.I,
)
# A side remark: in "I've scheduled it — though you should know that Friday is
# a holiday", what follows the dash takes nothing back.
_REMARK = re.compile(r"\s[—–-]{1,2}\s.*", re.DOTALL)


def reply_differs(text: str, view: RunView, effects: Sequence[Effect]) -> bool:
    """Say whether the reply claims a change and the record holds none.

    `effects` are the session's rows. A session that changed anything
    before, or tried to, is left alone, since its reply may speak of that.
    So is a run that called a tool whose changes the ledger does not hold.
    A helper's reply is left alone too: it goes to the run that asked for
    it, and you read that run's reply.
    """
    if view.parent_session is not None:
        return False
    if any(effect.action.action_class != "read" for effect in effects):
        return False
    if any(call.key[0] in _CHANGE_OUTSIDE_THE_LEDGER for call in view.calls):
        return False
    return claims_a_change(text)


def claims_a_change(text: str) -> bool:
    """Say whether a sentence of the reply says the model changed something."""
    return any(_claims(sentence) for sentence in _sentences(text))


def _sentences(text: str) -> Iterator[str]:
    for pattern in (_CODE_BLOCK, _QUOTED_LINE, _LETTER, _QUOTED_WORDS, _WEB_ADDRESS):
        text = pattern.sub(" ", text)
    yield from _SENTENCE_END.split(text)


def _claims(sentence: str) -> bool:
    if sentence.rstrip().endswith("?"):
        return False
    return _says_it(_REMARK.sub("", sentence)) or _says_it(sentence)


def _says_it(sentence: str) -> bool:
    if _NOT_THIS_RUN.search(sentence):
        return False
    if _I_ALWAYS.search(sentence):
        return True
    names_a_path = _PATH.search(sentence) is not None
    if _I_WITH_A_THING.search(sentence):
        return names_a_path or _THING.search(sentence) is not None
    # A list is often a summary of what someone else did, such as a
    # project's changes, so its lines count only when they say "I".
    if _LIST_MARK.match(sentence):
        return False
    return names_a_path and _STARTS.match(sentence) is not None
