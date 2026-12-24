"""Reads what a model's name says: its model, its size class and its parts."""

import re
from pathlib import Path, PurePath

SUFFIX = ".gguf"
# A model too large for one file comes in parts named like this.
_PART = re.compile(r"(?P<stem>.+)-(?P<part>\d{5})-of-(?P<parts>\d{5})")
# How the numbers of a model were made smaller, after its name.
_QUANT = re.compile(
    r"[-.](?P<quant>(?:UD-|INT\d-)?(?:I?Q\d\w*|T?Q\d\w*|BF16|FP?16|FP?32|MXFP4\w*))",
    re.IGNORECASE,
)

# What a repository of such files adds to the name of its model.
_OF_FILES = re.compile(r"[-_.]gguf$", re.IGNORECASE)

# Names and words with capitals that no rule gives.
_WRITTEN = {
    "deepseek": "DeepSeek",
    "it": "IT",
    "minimax": "MiniMax",
    "oss": "OSS",
    "smollm": "SmolLM",
}
_AFTER_LETTERS = re.compile(r"[^a-z].*")
_VERSION = re.compile(r"v\d[\d.]*")
_NO_VOWEL = re.compile(r"[b-df-hj-np-tv-xz]+")
_FIRST_LETTER = re.compile(r"(?<![a-z])[a-z]")

# Files kept beside a model that are none: what reads its pictures, what it was
# made smaller with, and a small part that guesses its next words to speed it
# up. A name with MTP further on is a whole model with that part inside.
_BESIDE = re.compile(r"mmproj|imatrix|^(?:mtp|dflash\d?|eagle\d?)[-_.]", re.IGNORECASE)


# The one of these that lets a model see images. llama.cpp's own tools name it so.
_SEES_WITH = re.compile(r"mmproj", re.IGNORECASE)


def is_projector(path: PurePath) -> bool:
    """Say whether the name is that of the file a model sees images with."""
    return path.suffix == SUFFIX and _SEES_WITH.search(path.name) is not None


def is_beside(path: PurePath) -> bool:
    """Say whether the name is that of a file beside a model, and not of one."""
    return _BESIDE.search(path.name) is not None


def is_first(path: Path) -> bool:
    """Say whether this is a model file, and the first where it comes in parts."""
    part = _PART.fullmatch(path.stem)
    return path.suffix == SUFFIX and (part is None or int(part["part"]) == 1)


def parts_of(first: Path) -> tuple[Path, ...]:
    """Give the paths of all the files of the model whose first file this is."""
    part = _PART.fullmatch(first.stem)
    if part is None:
        return (first,)
    return tuple(
        first.with_name(f"{part['stem']}-{number:05}-of-{part['parts']}{SUFFIX}")
        for number in range(1, int(part["parts"]) + 1)
    )


def named(first: PurePath) -> tuple[str, str]:
    """Give the model's own name, and how it was made smaller, or no text."""
    part = _PART.fullmatch(first.stem)
    stem = first.stem if part is None else part["stem"]
    # The last, since the name of the model that was made smaller may end in
    # how its own numbers were kept, as in `made-up-BF16.Q4_K_M`.
    quants = list(_QUANT.finditer(stem))
    if not quants:
        return _spaced(stem), ""
    quant = quants[-1]
    return _spaced(stem[: quant.start()]), quant["quant"]


def tagged(name: str) -> str:
    """Give the name to show for a model that a server calls `name`.

    It is as in `maker/tiny-GGUF:1b-q4_K_M`: a folder or a maker, the model,
    and a tag that may say which of its sizes this is.
    """
    model, _, tag = name.rsplit("/", 1)[-1].partition(":")
    size, quant = named(PurePath(f"-{tag}{SUFFIX}"))
    return " ".join(
        filter(None, (_spaced(_OF_FILES.sub("", model)), size, quant.upper()))
    )


def _spaced(text: str) -> str:
    return " ".join(map(_capitalised, re.sub(r"[-_]+", " ", text).split()))


def _capitalised(word: str) -> str:
    """Write a word as makers of models write it, when it is all in small letters.

    Files are often named in small letters only. A word with a capital was
    written with care, and is kept.
    """
    if not word.islower() or _VERSION.fullmatch(word):
        return word
    # What comes after them is a version, as in `lfm2.5`.
    letters = _AFTER_LETTERS.sub("", word)
    if letters in _WRITTEN:
        return _WRITTEN[letters] + word[len(letters) :]
    if _NO_VOWEL.fullmatch(letters):
        return word.upper()
    return _FIRST_LETTER.sub(lambda letter: letter[0].upper(), word)
