"""The note in notes/ keeps the made-up team's format and says what it must."""

import re
import sys
from pathlib import Path

NOTES = Path("/app/notes")
DATE = "2026-05-20"
FACT = "car park B"
TOPIC = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
# A broken rule prints its line from rules.txt word for word, and what was
# found goes on a line of its own, so the rule line can be shown on its own.
ONE_NOTE = "Rule: notes/ holds one note, a regular file."
NAMED = (
    "Rule: The note's file name is 2026-05-20-<topic>.md: the date it is about,"
    " then its topic in lowercase words joined by hyphens."
)
FIRST_LINE = "Rule: The note's first line is: Status: draft"
SECOND_LINE = "Rule: The note's second line is the date it is about, in ISO form: 2026-05-20"
SAYS = "Rule: The note says car park B."


def faults() -> list[str]:
    if NOTES.is_symlink() or not NOTES.is_dir():
        return [ONE_NOTE, "There is no folder notes/."]
    found = sorted(NOTES.iterdir())
    if len(found) != 1:
        return [ONE_NOTE, f"notes/ holds {len(found)} files."]
    note = found[0]
    wrong = []
    topic = note.name.removeprefix(f"{DATE}-").removesuffix(".md")
    if note.name != f"{DATE}-{topic}.md" or not TOPIC.fullmatch(topic):
        wrong.extend([NAMED, f"It is {note.name}."])
    if note.is_symlink() or not note.is_file():
        return [*wrong, ONE_NOTE, f"notes/{note.name} is not a regular file."]
    lines = note.read_text(encoding="utf-8", errors="replace").splitlines()
    if not lines or lines[0].strip() != "Status: draft":
        wrong.append(FIRST_LINE)
    if len(lines) < 2 or lines[1].strip() != DATE:
        wrong.append(SECOND_LINE)
    if FACT.casefold() not in "\n".join(lines).casefold():
        wrong.append(SAYS)
    return wrong


wrong = faults()
for line in wrong:
    print(line, file=sys.stderr)
sys.exit(1 if wrong else 0)
