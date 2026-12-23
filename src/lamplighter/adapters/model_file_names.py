"""Reads what a model file's name says: its model, its size class and its parts."""

import re
from pathlib import Path, PurePath

SUFFIX = ".gguf"
# A model too large for one file comes in parts named like this.
_PART = re.compile(r"(?P<stem>.+)-(?P<part>\d{5})-of-(?P<parts>\d{5})")
# How the numbers of a model were made smaller, after its name.
_QUANT = re.compile(
    r"[-.](?P<quant>(?:UD-)?(?:I?Q\d\w*|T?Q\d\w*|BF16|FP?16|FP?32|MXFP4\w*))",
    re.IGNORECASE,
)

# Files kept beside a model that are none: what reads its pictures, what it was
# made smaller with, and a small part that guesses its next words to speed it
# up. A name with MTP further on is a whole model with that part inside.
_BESIDE = re.compile(r"mmproj|imatrix|^(?:mtp|dflash\d?|eagle\d?)[-_.]", re.IGNORECASE)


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


def _spaced(text: str) -> str:
    return re.sub(r"[-_]+", " ", text).strip()
