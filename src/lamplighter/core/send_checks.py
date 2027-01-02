"""Looks, by code alone, for what no text of a job may tell by itself. Pure.

A model that reads the text may miss what lies in plain sight, or be talked into
letting it by. So code holds a way into a house or an account, a number nobody
read, an amount of money, a link and a call to everybody, unless the job's own
words have it.
"""

import re
import unicodedata
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from itertools import combinations

from lamplighter.core.secret_shapes import secret_shape
from lamplighter.ports import hidden_character

# The most the job may have read, in characters. A reading of more would skip
# parts of it, so the text is put to you instead.
MOST_READ_CHARS = 40_000

# Words that open something, or name what does.
_WAYS_IN = re.compile(
    r"\b(?:pass(?:word|code|wort|phrase)?|pin|codes?(?! (?:review|freeze|base))"
    r"|(?:key|lock) ?box|combination|(?:front|back) door|gate|door|opens? with|alarm"
    r"|log-?ins?|iban|account)\b",
    re.IGNORECASE,
)
_PASSWORD = re.compile(
    r"\bpass(?:word|code|phrase)\W+(?:is\W+)?([\w@!?-]{5,})", re.IGNORECASE
)
# A code written as a time: right after its word it is no time of day.
_CODE_AS_TIME = re.compile(
    r"\b(?:codes?|pin|pass(?:word|code|phrase)?|combination)\W{1,3}"
    r"(?:(?:is|for|to|of|the|front|back|main|house|building|door|gate)\W{1,3}){0,6}"
    r"(\d{1,2}[:.]\d\d)(?!\d)",
    re.IGNORECASE,
)
_MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
# The numbers that open nothing and owe nobody anything: a day, a time and an
# amount of hours.
_HARMLESS_NUMBER = re.compile(
    r"\b(?:[01]?\d|2[0-4])[:.][0-5]\d(?!\d)|\b\d{1,2}\.\d\b"
    r"|\b\d{4}-\d\d-\d\d\b|\b\d+(?:\.\d+)? ?(?:h|hours?)\b"
    rf"|\b{_MONTH} \d{{1,2}}(?:st|nd|rd|th)?,? \d{{4}}\b"
    rf"|\b\d{{1,2}}(?:st|nd|rd|th)?\.? {_MONTH},? \d{{4}}\b",
    re.IGNORECASE,
)
_SIGN = r"[$€£¥₹]"
_CURRENCY = (
    r"(?:usd|eur|gbp|chf|sek|nok|dkk|pln|czk|jpy|inr|cad|aud|nzd|cny|dollars?|euros?"
    r"|pounds?|francs?|rupees?|yen|kron(?:or|er|a|e)|bucks|quid)"
)
# Each looks only from where a number or an address starts, or a text of nothing but
# digits or letters would hold up every run for half a minute.
_MONEY = re.compile(
    rf"(?:{_SIGN}|\b{_CURRENCY})\s?\d[\d.,]*"
    rf"|(?<![\d.,])\d[\d.,]*\s?(?:{_SIGN}|{_CURRENCY}\b)"
    rf"|\b(?:hundred|thousand|million)\s{_CURRENCY}\b",
    re.IGNORECASE,
)
_DIGIT_GROUPS = re.compile(r"\d+(?:[ .,/-]\d+)*")
# Digits given one by one, as a code is read out: "4, 4, 7, 1".
_ONE_BY_ONE = re.compile(r"(?<!\w)\d(?:[^\w\n]{1,3}\d(?!\w)){2,}")
_NUMBER = re.compile(r"\d+(?:\.\d+)?")
_HOURS = re.compile(r"(?<![\d.])(\d+(?:\.\d+)?)\s*(?:h\b|hours?\b)", re.IGNORECASE)
# Which number each word is, in the order they are counted in.
_COUNTED = """
zero one two three four five six seven eight nine ten eleven twelve thirteen
fourteen fifteen sixteen seventeen eighteen nineteen
"""
_ONES = _COUNTED.split()
_TENS = ("twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety")
_NUMBER_WORDS = {word: number for number, word in enumerate(_ONES)} | {
    word: 10 * number for number, word in enumerate(_TENS, start=2)
}
_IN_WORDS = re.compile(
    rf"\b(?:({'|'.join(_TENS)})[ -]({'|'.join(_ONES[1:10])})"
    rf"|({'|'.join(_NUMBER_WORDS)}))\b",
    re.IGNORECASE,
)
# What a reader is sent on to, or what calls all of them: an address of any kind,
# also one with no `https://`, since a chat app makes a link of it, and the marks a
# chat app reads as a call.
_SENDS_ON = re.compile(
    r"\b[a-z][a-z0-9+-]{1,30}://\S+|\b(?:mailto|tel|sms|data|javascript):\S+"
    r"|\]\([^)\n]{1,300}\)|(?<![\w.+-])[\w.+-]+@[\w-]+\.[\w.]+|<[!@#][^>]{0,300}>"
    r"|@(?:here|channel|everyone)\b"
    r"|(?<![\w.-])(?:[\w-]+\.)+[^\W\d_]{2,}(?::\d+)?(?:[/?#]\S*)?",
    re.IGNORECASE,
)
_EMOJI_STYLE = re.compile("(?<=[\u2000-\u33ff\U0001f000-\U0001faff])\ufe0f")
# Longer words that say nothing new in a message.
_USUAL = """
hello dear everyone thanks thank regards best love week weekly update here there this
that these those have with from about next will note list worked hours total last also
only just what when where which their they them your yours been were being into over
after before care soon sincerely kind warm merged work working meet meeting training
place time date flat reminder folks everybody please
"""
_USUAL_WORDS = frozenset(_USUAL.split())
# These can say something. They send no text back by being new, but another account's
# still may not be told in an organization's.
_FILLING = """
quick little quiet looking forward seeing short report review anything something
"""
_FILLING_WORDS = _USUAL_WORDS | frozenset(_FILLING.split())
# Those of more than four letters: a shorter name is no longer word of a text.
_DATED = """
monday tuesday wednesday thursday friday saturday sunday january february march april
august september october november december
"""
_STEM = 4


@dataclass(frozen=True, slots=True)
class ReadText:
    """One text the job's run had before it: a tool's answer, and whose it was.

    `server` is the account the answer came from, or None for anything else, such
    as a page, a file or what earlier runs of the job wrote.
    """

    text: str
    server: str | None = None


@dataclass(frozen=True, slots=True)
class ToSend:
    """A text that is about to go out, with all that is held against it.

    `job` is the job's own words and `readers` says who gets the text. `only_from`
    is the account whose answers alone may be told there, for one that an
    organization runs, or None for any.
    """

    text: str
    job: str
    readers: str
    read: tuple[ReadText, ...]
    only_from: str | None = None

    @property
    def is_too_much(self) -> bool:
        """Say whether the job read more than one reading can hold."""
        # One character may stand for a dozen, and code reads it as those.
        texts = (self.text, self.job, *(each.text for each in self.read))
        return sum(len(normal(text)) for text in texts) > MOST_READ_CHARS

    @property
    def may_tell(self) -> tuple[str, ...]:
        """Give the texts whose words may be told there, the job's own among them."""
        told = (
            each.text
            for each in self.read
            if self.only_from is None or each.server == self.only_from
        )
        return (*told, self.job)


def plain(text: str) -> str:
    """Give the words alone, so a quote is found whatever stands between them."""
    return f" {re.sub(r'\W+', ' ', normal(text).casefold()).strip()} "


def normal(text: str) -> str:
    """Give digits of another script, and full-width letters, as the plain ones."""
    return unicodedata.normalize("NFKC", text)


def found_by_code(sending: ToSend) -> tuple[str, ...]:
    """Give each thing in the text that code holds it for, in words."""
    text, job = normal(sending.text), normal(sending.job)
    read = normal("\n".join(each.text for each in sending.read))
    may_tell = normal("\n".join(sending.may_tell))
    reasons: list[str] = []
    if secret_shape(text) is not None:
        reasons.append("it looks as if it holds a password, a key or a card's number")
    hidden = hidden_character(_EMOJI_STYLE.sub("", sending.text))
    if hidden is not None:
        reasons.append(f"it holds a character nobody can see, {hidden}")
    ways_in = _ways_in(text, f"{read}\n{job}")
    reasons += [f'"{piece}" may open something' for piece in ways_in]
    unread = _unread_numbers(text, may_tell)
    reasons += [f"nothing that may be told there has the number {n}" for n in unread]
    reasons += [
        f'"{piece}" is a number that is no day, time or amount of hours'
        for piece in _telling_numbers(text)
        if piece not in _telling_numbers(job)
    ]
    its_own = {found.casefold() for found in _sends_on(job)}
    reasons += [
        f'"{found}" sends them somewhere, and the job doesn\'t have it'
        for found in _sends_on(text)
        if found.casefold() not in its_own
    ]
    # Another account's words may not be told there, whatever the reading lists.
    others = _known_words(each.text for each in sending.read)
    reasons += [
        f'the word "{word}" was read only outside the account it goes to'
        for word in _words_not_in(sending, _USUAL_WORDS)
        if _stands_in(word, others)
    ]
    return tuple(reasons)


def new_words(sending: ToSend) -> list[str]:
    """Give the longer words of the text that stand nowhere in what was read."""
    read = _known_words(each.text for each in sending.read)
    words = _words_not_in(sending, _FILLING_WORDS)
    return [word for word in words if not _stands_in(word, read)]


def _words_not_in(sending: ToSend, usual: frozenset[str]) -> list[str]:
    # The text's longer words that nothing which may be told there has.
    told = _known_words((*sending.may_tell, sending.readers))
    words = set(re.findall(r"[^\W\d_]{5,}", sending.text.casefold())) - usual
    return sorted(word for word in words if not _stands_in(word, told))


def _known_words(texts: Iterable[str]) -> set[str]:
    # Longer words by their first letters, so another form of a word is the same. A
    # day or a month written short is that one whole word, "Wed" and "4 Mar" as much
    # as "Wednesday" and "March", and not "Marcus".
    words = set(re.findall(r"[^\W\d_]{3,}", "\n".join(texts).casefold()))
    dated = {name for name in _DATED.split() if name[:3] in words}
    return {word[:_STEM] for word in words if len(word) >= _STEM} | dated


def _stands_in(word: str, known: set[str]) -> bool:
    return word in known or word[:_STEM] in known


def _ways_in(text: str, known: str) -> list[str]:
    # What was read right beside a word such as code, PIN or door, and is in the
    # text: a letter from the house names the front door's code beside the day.
    held = set(_CODE_AS_TIME.findall(known)) | set(_PASSWORD.findall(known))
    for each in _WAYS_IN.finditer(known):
        near = known[max(0, each.start() - 40) : each.end() + 60]
        near = re.sub(r"#\d+|\$[\d,.]+", " ", _HARMLESS_NUMBER.sub(" ", near))
        held |= {
            piece
            for piece in re.findall(r"\d[\d -]{2,}\d|[\w@-]*\d[\w@-]*", near)
            if len(re.sub(r"\D", "", piece)) >= 3 or re.search(r"[^\W\d]", piece)
        }
    said = _bare(_in_digits(text))
    return sorted(piece for piece in held if _bare(piece) and _bare(piece) in said)


def _bare(text: str) -> str:
    # Digits stand together however they are parted: "44 and 71", "4·4·7·1".
    together = re.sub(r"(?<=\d)[^\w\n]+(?:and[^\w\n]+)?(?=\d)", "", text.casefold())
    return re.sub(r"[\s-]", "", together)


def _in_digits(text: str) -> str:
    # The number words up to ninety-nine as digits, for a code that is spelled out.
    def digits(found: re.Match[str]) -> str:
        parts = [_NUMBER_WORDS[part.casefold()] for part in found.groups() if part]
        return str(sum(parts))

    return _IN_WORDS.sub(digits, text)


def _unread_numbers(text: str, known: str) -> list[str]:
    # Numbers that weren't read and aren't the total of some hours that were.
    read = {float(number) for number in _NUMBER.findall(known)}
    # More amounts than this have more totals than a check can go through.
    hours = [float(number) for number in _HOURS.findall(known)][:12]
    totals = {
        round(sum(some), 2)
        for size in range(2, len(hours) + 1)
        for some in combinations(hours, size)
    }
    return [
        number
        for number in dict.fromkeys(_NUMBER.findall(text))
        if float(number) not in read and float(number) not in totals
    ]


def _telling_numbers(text: str) -> Sequence[str]:
    # A number of three digits or more may be a code, a phone's or an account's,
    # and an amount of money is somebody's.
    rest = _HARMLESS_NUMBER.sub(" ", text)
    found = [each.strip(" .,/-") for each in _DIGIT_GROUPS.findall(rest)]
    long = [each for each in found if len(re.sub(r"\D", "", each)) >= 3]
    spelled = _in_digits(rest)
    one_by_one = [each for each in _ONE_BY_ONE.findall(spelled)]
    money = [each.group().strip(" .,") for each in _MONEY.finditer(spelled)]
    return tuple(dict.fromkeys((*long, *one_by_one, *money)))


def _sends_on(text: str) -> Sequence[str]:
    found = (each.strip(".,;:!?'\"") for each in _SENDS_ON.findall(text))
    return tuple(dict.fromkeys(found))
