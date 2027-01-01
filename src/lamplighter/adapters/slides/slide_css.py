"""What a slide's style may hold.

The safe view already keeps a page from loading anything. This is the wall
before it: a style with an address in it is never saved at all.
"""

import re

_COMMENT = re.compile(r"/\*.*?(\*/|\Z)", re.DOTALL)
# A function that takes an address. `image(` also ends `-webkit-image(`.
_ADDRESS = re.compile(r"(url|image|image-set|cross-fade|src|element)\s*\(", re.I)
_DRAWN = re.compile(r"::?(before|after|marker)\b", re.I)
# A move is measured as it is seen. A turned or stretched text is not.
_TURNED = re.compile(
    r"\b(rotate|scale|skew|matrix)(x|y|z|3d)?\s*\("
    r"|(?<![\w-])(rotate|scale|zoom|writing-mode)\s*:",
    re.I,
)
# It lets a page be typed in where the app doesn't expect it.
_TYPED_IN = re.compile(r"user-modify", re.I)
_FIXED = re.compile(r"position\s*:\s*(fixed|sticky)", re.I)
# The fonts a style names, which `font` can do too, after the size.
_FONT = re.compile(r"(?<![\w-])font(?:-family)?\s*:([^;}]*)", re.I)
_FONT_OF_THE_LOOK = re.compile(r"var\(\s*--(heading|text)-font\b|^\s*inherit\b", re.I)

_NAME = re.compile(r"[\w-]+")
_CLASS = re.compile(r"\.([\w-]+)")
# Such a rule can name a new class and still change what stands outside it.
_REACHES_OUT = re.compile(r"[+~&\[]|:(not|has|is|where)\b", re.I)


def clean_css(css: str) -> str:
    """Give a style without its comments, which can hide a word from a check."""
    return _COMMENT.sub(" ", css).strip()


def wrong_in_css(css: str) -> tuple[str, ...]:
    """Say what a style without comments may not hold, in words for the model."""
    found: list[str] = []
    if "\\" in css:
        found.append("Write the style without backslashes.")
    if "<" in css:
        found.append("The style can't hold a <.")
    if "@" in css:
        found.append("Leave out every @ rule, such as @import and @media.")
    if _ADDRESS.search(css):
        found.append("The style can't use a picture or an address, such as url().")
    if _TYPED_IN.search(css):
        found.append("Leave out user-modify.")
    if css.count("{") != css.count("}"):
        found.append("A { or a } is missing in the style.")
    return tuple(found)


def css_faults(css: str) -> tuple[str, ...]:
    """Say what a deck's saved style should do otherwise. None of it is unsafe."""
    found: list[str] = []
    if _DRAWN.search(css):
        found.append(
            "Don't draw with ::before, ::after or ::marker: a file would lose it. "
            "Write the number or the sign as text in its own element."
        )
    found += turned(css)
    if _FIXED.search(css):
        found.append("Use position: absolute or relative, not fixed or sticky.")
    if any(not _FONT_OF_THE_LOOK.search(each) for each in _FONT.findall(css)):
        found.append(
            "Leave out font-family, or write font-family: var(--heading-font) or "
            "font-family: var(--text-font). Another font stays when the look changes."
        )
    return tuple(found)


def turned(css: str) -> tuple[str, ...]:
    """Say so when a style turns or stretches something."""
    if not _TURNED.search(css):
        return ()
    return (
        "Don't turn or stretch anything with rotate, scale, skew, zoom or "
        "writing-mode: a file would lose it. Set its size and place instead.",
    )


def without_rules_of(css: str, deck: str) -> str:
    """Leave out each rule that the deck's style has already, word for word.

    Set once more, it would stand after the others and win over them.
    """
    there = {" ".join(rule.split()) for rule in _rules(deck)}
    return "".join(r for r in _rules(css) if " ".join(r.split()) not in there).strip()


def _rules(css: str) -> list[str]:
    """Give each rule with all that stands in it, and what is left at the end."""
    rules, start, depth = list[str](), 0, 0
    for at, sign in enumerate(css):
        depth += (sign == "{") - (sign == "}")
        if sign == "}" and depth <= 0:
            rules.append(css[start : at + 1])
            start = at + 1
    return [*rules, css[start:]]


def only_for_new(css: str, deck: str) -> bool:
    """Say whether each rule is for a class that the text of the deck never names.

    What is left open at the end would reach into the rules that are added later.
    """
    *rules, rest = css.split("}")
    if rest.strip():
        return False
    used = set(_NAME.findall(deck))
    picks = [pick for rule in rules for pick in rule.partition("{")[0].split(",")]
    return not any(
        _REACHES_OUT.search(pick) or set(_CLASS.findall(pick)) <= used for pick in picks
    )
