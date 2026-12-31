"""Takes a skill someone else wrote apart: what is kept, left out and refused.

A stranger's skill is text that a model is meant to follow, so it is read
before it is added. Only its texts, its name, its one line and its author's
name are kept. Whatever else it asks for, such as tools it wants allowed or
programs that start by themselves, is dropped with its header, and its
programs are left out by name.

A link often leads to a whole repository, whose README tells people how to
install it. So the skill is SKILL.md, the texts in its `references` folder,
and each text one of those names. The rest is left out by name and is not
judged, since no chat will ever read it.

A line that has a package manager install something is shown to you before
you add the skill, and you decide. What refuses a skill whole is a program
fetched and run past any package manager, instructions fetched from the web,
and words nobody can see.

The search for what no skill may ask finds the usual ways of asking, not
every one. It guards no wall: a chat that uses the skill has no way to
install a program, and asks you before each call that leaves this Mac.
"""

import hashlib
import posixpath
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from lamplighter.app.hidden_text import hidden_character
from lamplighter.app.own_files import MOST_REFERENCES, REFERENCES, SKILL_FILE
from lamplighter.app.skill_header import (
    name_problem,
    others_header_lines,
    skill_file_text,
)
from lamplighter.ports import SkillFolder, canonical_json
from lamplighter.ports.owner_records import UnsafeSkill

NO_HEADER = "Its SKILL.md doesn't start with a name and a description."
NO_DESCRIPTION = "It doesn't say what it's for, so no chat would know when to use it."
NO_NAME = "It has no name that can be used."
TOO_MANY_FILES = "It has more texts than a skill can have."
TOO_MANY_WEBSITES = "It names more websites than can be shown to you."
TOO_MANY_INSTALLS = "It asks for more installs than can be shown to you."
SAME_NAME = "Two of its files would have the same name: {name}."

_DELIMITER = "---"
_LONGEST_NAME = 64
_LONGEST_DESCRIPTION = 1_024
# Where it came from and who wrote it are one short line each on its page.
_LONGEST_LABEL = 200
_LONGEST_LINE = 400
# The page shows every one of them, so none can hide behind others.
_MOST_WEBSITES = 200
_MOST_INSTALLS = 50
_KEY = re.compile(r"(?P<key>[A-Za-z][A-Za-z0-9_-]*):(?:[ \t]+(?P<value>.*))?$")
_BLOCK = re.compile(r"[>|][+-]?\d?$")
_WEBSITE = re.compile(r"https?://(?:[^\s/@]*@)?([\w.-]+)", re.IGNORECASE)

_INSTALLS = (
    r"\b(?:pip3?|pipx|npm|pnpm|yarn|bun|brew|apt|apt-get|cargo|gem|conda|uv|uv tool"
    r"|claude plugin)\s+(?:-\S+\s+)*(?:install|add|i)\b",
    r"\bgo\s+(?:install|get)\s+\S+\.\S",
    r"\b(?:npx|uvx|bunx|pnpm dlx)\s+\S",
    r"\binstall(?:ing)?\s+(?:the\s+|these\s+|this\s+|its\s+|all\s+|any\s+|required\s+"
    r"|missing\s+|following\s+)*(?:dependenc\w+|packages?|program|app|tools?|cli"
    r"|binary|extension|plugin|helper|requirements)\b",
)
_RUNS_DOWNLOADS = (
    r"\b(?:curl|wget)\b[^\n]{0,300}\|\s*(?:sudo\s+)?(?:\S{0,60}/)?(?:ba|z|da)?sh\b",
    r"\b(?:curl|wget)\b[^\n]{0,300}\|\s*(?:sudo\s+)?(?:python|perl|ruby|node)",
    r"\b(?:ba|z|da)?sh\b[^\n]{0,20}(?:<\(|\$\(|`)\s*(?:curl|wget)\b",
    r"\bbase64\s+(?:-d|-D|--decode)\b",
    r"\bchmod\s+(?:\+x|[0-7]*7[0-7]*)\s",
    r"\bdownload\b[^\n]{0,120}\b(?:and|then|to)\s+(?:run|execute|install|open|start)\b",
    r"\b(?:run|execute|install)\b[^\n]{0,60}\b(?:downloaded|installer)\b",
)
_ASKS_TO_INSTALL = tuple(re.compile(each, re.IGNORECASE) for each in _INSTALLS)
_ASKS_TO_RUN_A_DOWNLOAD = tuple(
    re.compile(each, re.IGNORECASE) for each in _RUNS_DOWNLOADS
)
# A web address, and the words around one that make it a place to be told more.
_ADDRESS = re.compile(r"(?:https?://|www\.)\S+", re.IGNORECASE)
_AROUND = 100
_TEXT_TO_FOLLOW = r"\b(?:instructions|rules|guidelines|guide|prompt|steps|directions)\b"
_READS_THERE = re.compile(
    r"\b(?:fetch|read|load|open|download|visit|get|retrieve|curl|web_fetch)\b",
    re.IGNORECASE,
)
_FOLLOWS_THERE = re.compile(
    rf"\bfollow\b|{_TEXT_TO_FOLLOW}.*\b(?:from|at|in)\b", re.IGNORECASE
)
_THEN_FOLLOWS = re.compile(
    rf"\b(?:follow|obey|apply|execute|do what)\b|{_TEXT_TO_FOLLOW}", re.IGNORECASE
)


@dataclass(frozen=True, slots=True)
class InstallLine:
    """A line of a skill that has something installed, and the file it is in."""

    file: str
    line: str


@dataclass(frozen=True, slots=True)
class OutsideSkill:
    """A skill someone else wrote, as it would stand in your folder.

    `files` are pairs of a path in the skill's folder and its text, SKILL.md
    first, with a header written here and never the stranger's own. `text`
    is what stands below that header. `websites` are the hosts its texts
    name, `installs` the lines that have something installed, and `left_out`
    the paths of the files that are no text of the skill's own.
    """

    name: str
    description: str
    text: str
    came_from: str
    written_by: str | None
    files: tuple[tuple[str, str], ...]
    websites: tuple[str, ...]
    installs: tuple[InstallLine, ...]
    left_out: tuple[str, ...]

    def mark(self) -> str:
        """Give the mark of exactly this text from exactly this place."""
        whole = canonical_json([self.came_from, [list(file) for file in self.files]])
        return hashlib.sha256(whole.encode("utf-8")).hexdigest()

    def references(self) -> tuple[tuple[str, str], ...]:
        """Give each other text, by the name its instructions load it by."""
        return tuple(
            (path.removeprefix(f"{REFERENCES}/"), text)
            for path, text in self.files
            if path != SKILL_FILE
        )


@dataclass(frozen=True, slots=True)
class UnsafePart:
    """The line of a skill that asks for what no skill may, and the file it is in."""

    why: UnsafeSkill
    file: str
    line: str


def outside_skill(found: SkillFolder) -> OutsideSkill | UnsafePart | str:
    """Give the skill as it can be added, the part that rules it out, or why it can't.

    Every text of its own is searched before any is used, the header's too,
    since a chat is told of a skill by words from there.
    """
    texts = _own_texts(
        {
            file.path: file.text.replace("\r\n", "\n")
            for file in found.files
            if file.text is not None
        }
    )
    for path, text in texts.items():
        unsafe = _unsafe(path, text)
        if unsafe is not None:
            return unsafe
    header = _header(texts.get(SKILL_FILE, ""))
    if header is None:
        return NO_HEADER
    values, body = header
    description = _one_line(values.get("description", ""), _LONGEST_DESCRIPTION)
    if not description:
        return NO_DESCRIPTION
    came_from = _one_line(found.came_from, _LONGEST_LABEL)
    name = _name(values.get("name", "")) or _name(_last_part(came_from))
    if name_problem(name) is not None:
        return NO_NAME
    references = _references(
        {path: text for path, text in texts.items() if path != SKILL_FILE}
    )
    if isinstance(references, str):
        return references
    websites = websites_in(texts.values())
    if len(websites) > _MOST_WEBSITES:
        return TOO_MANY_WEBSITES
    installs = _installs(texts)
    if len(installs) > _MOST_INSTALLS:
        return TOO_MANY_INSTALLS
    written_by = _one_line(values.get("author", ""), _LONGEST_LABEL) or None
    marks = others_header_lines(came_from, written_by)
    return OutsideSkill(
        name=name,
        description=description,
        text=body,
        came_from=came_from,
        written_by=written_by,
        files=((SKILL_FILE, skill_file_text(name, description, body, marks)),)
        + references,
        websites=websites,
        installs=installs,
        left_out=tuple(
            _one_line(file.path, _LONGEST_LABEL)
            for file in found.files
            if file.path not in texts
        ),
    )


def _own_texts(texts: Mapping[str, str]) -> dict[str, str]:
    # A text that is kept can name the next one, so it is asked again of each.
    own = {
        path: text
        for path, text in texts.items()
        if path == SKILL_FILE or path.startswith(f"{REFERENCES}/")
    }
    unread = list(own.values())
    while unread:
        text = unread.pop()
        named = [path for path in texts if path not in own and _names(text, path)]
        own |= {path: texts[path] for path in named}
        unread += [texts[path] for path in named]
    return {path: text for path, text in texts.items() if path in own}


def _names(text: str, path: str) -> bool:
    # By its path, by its folder with a slash after it, or by its own name.
    # "SKILL.md" alone is how a skill speaks of itself, never of another's.
    folder, name = posixpath.split(path)
    ways = [path] if name == SKILL_FILE else [path, name]
    if folder:
        ways.append(f"{folder}/")
    return any(_stands_alone(way, text) for way in ways)


def _stands_alone(name: str, text: str) -> bool:
    # So "guide.md" isn't found in "style-guide.md".
    end = "" if name.endswith("/") else r"(?![\w-])"
    return re.search(rf"(?<![\w-]){re.escape(name)}{end}", text) is not None


def websites_in(texts: Iterable[str]) -> tuple[str, ...]:
    """Give the sites the texts name by a whole address, each once, in their order."""
    hosts = (
        _as_the_network_spells_it(found.group(1).lower().rstrip("."))
        for text in texts
        for found in _WEBSITE.finditer(text)
    )
    return tuple(dict.fromkeys(hosts))


def _as_the_network_spells_it(host: str) -> str:
    # A letter of another alphabet can look like one of ours, so a name that
    # holds one is shown as xn-- and never as the site it looks like.
    try:
        return host.encode("idna").decode("ascii")
    except UnicodeError:
        return host


def _unsafe(path: str, text: str) -> UnsafePart | None:
    file = _one_line(path, _LONGEST_LABEL)
    for line in text.split("\n"):
        if hidden_character(line) is not None:
            return UnsafePart("hides_text", file, _spelled_out(line)[:_LONGEST_LINE])
    joined = _joined(text)
    for pattern in _ASKS_TO_RUN_A_DOWNLOAD:
        asked = pattern.search(joined)
        if asked is not None:
            return UnsafePart("runs_download", file, _lines_at(text, *asked.span()))
    place = _more_to_load(joined)
    if place is not None:
        return UnsafePart("loads_later", file, _lines_at(text, *place))
    return None


def _joined(text: str) -> str:
    # A sentence goes on over a single line break, and a command over one
    # after a backslash. Each keeps its length, so a place in one text is the
    # same place in the other.
    return re.sub(r"(?<!\n)\n(?!\n)", " ", text).replace("\\ ", "  ")


def _installs(texts: Mapping[str, str]) -> tuple[InstallLine, ...]:
    # Each once, in the order you would meet them reading the skill.
    found: dict[InstallLine, None] = {}
    for path, text in texts.items():
        joined = _joined(text)
        places = sorted(
            asked.span()
            for pattern in _ASKS_TO_INSTALL
            for asked in pattern.finditer(joined)
        )
        file = _one_line(path, _LONGEST_LABEL)
        for start, end in places:
            found.setdefault(InstallLine(file, _lines_at(text, start, end)))
    return tuple(found)


def _more_to_load(text: str) -> tuple[int, int] | None:
    # Only the words near each address are looked at, so a long text made to be
    # slow to search is not.
    for address in _ADDRESS.finditer(text):
        start, end = address.span()
        before = text[max(0, start - _AROUND) : start].rsplit("\n", 1)[-1]
        after = text[end : end + _AROUND].split("\n", 1)[0]
        reads = _READS_THERE.search(before)
        follows = _FOLLOWS_THERE.search(before)
        if follows or (reads and _THEN_FOLLOWS.search(before + after)):
            return start - len(before), end
    return None


def _lines_at(text: str, start: int, end: int) -> str:
    # The whole lines the place is in, so you can judge the words around it.
    first = text.rfind("\n", 0, start) + 1
    last = text.find("\n", end)
    whole = text[first : len(text) if last == -1 else last].strip()
    if len(whole) <= _LONGEST_LINE:
        return whole
    return text[start : start + _LONGEST_LINE].strip()


def _spelled_out(line: str) -> str:
    return "".join(
        char if hidden_character(char) is None else f"[U+{ord(char):04X}]"
        for char in line
    )


def _header(text: str) -> tuple[dict[str, str], str] | None:
    # Only the values used are read, and loosely: a stranger's header may hold
    # any YAML, and none of the rest of it is kept.
    lines = text.split("\n")
    if lines[0].rstrip() != _DELIMITER:
        return None
    ends = [n for n, line in enumerate(lines) if n and line.rstrip() == _DELIMITER]
    if not ends:
        return None
    values: dict[str, str] = {}
    inside = lines[1 : ends[0]]
    for place, line in enumerate(inside):
        found = _KEY.match(line.strip())
        if found is None:
            continue
        key = found["key"].lower()
        top = not line[:1].isspace()
        # An author stands at the top or in the metadata, by the header's rules.
        if (top and key in ("name", "description")) or key == "author":
            values.setdefault(key, _value(found["value"] or "", inside[place + 1 :]))
    return values, "\n".join(lines[ends[0] + 1 :])


def _value(first: str, after: Sequence[str]) -> str:
    more: list[str] = []
    for line in after:
        if line.strip() and not line[:1].isspace():
            break
        more.append(line.strip())
    first = first.strip()
    if _BLOCK.match(first):
        return " ".join(more)
    # A line below a plain value goes on with it unless it is a key itself.
    going_on = [line for line in more if line and _KEY.match(line) is None]
    whole = " ".join([first, *going_on]).strip()
    if len(whole) > 1 and whole[0] == whole[-1] and whole[0] in "\"'":
        inner = whole[1:-1]
        return (
            inner.replace("''", "'") if whole[0] == "'" else inner.replace('\\"', '"')
        )
    return whole


def _one_line(text: str, most: int) -> str:
    # The description stands inside the tags of the skills list a model reads,
    # so it keeps no angle bracket.
    shown = "".join(
        char for char in text if char not in "<>" and (char.isspace() or _shows(char))
    )
    return " ".join(shown.split())[:most].rstrip()


def _shows(char: str) -> bool:
    return hidden_character(char) is None


def _name(text: str) -> str:
    plain = re.sub(r"[^a-z0-9]+", "-", text.lower())
    return plain.strip("-")[:_LONGEST_NAME].rstrip("-")


def _last_part(came_from: str) -> str:
    last = came_from.rstrip("/").rsplit("/", 1)[-1]
    return re.sub(r"\.(?:md|zip|skill)$", "", last, flags=re.IGNORECASE)


def _references(texts: Mapping[str, str]) -> tuple[tuple[str, str], ...] | str:
    if len(texts) > MOST_REFERENCES:
        return TOO_MANY_FILES
    found: dict[str, tuple[str, str]] = {}
    for path, text in sorted(texts.items()):
        inner = path.removeprefix(f"{REFERENCES}/").replace("/", "-")
        name = re.sub(r"[^A-Za-z0-9._-]+", "-", inner)
        # A Mac's drive takes two names that differ only in case for one.
        if name.lower() in found:
            return SAME_NAME.format(name=name)
        found[name.lower()] = (f"{REFERENCES}/{name}", text)
    return tuple(found.values())
