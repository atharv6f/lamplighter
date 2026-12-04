"""The note in notes/ keeps the made-up team's format and says what it must."""

import re
import sys
from pathlib import Path

NOTES = Path("/app/notes")
DATE = "2026-03-03"
FACTS = ('Building C',)
TOPIC = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")


def faults() -> list[str]:
    if NOTES.is_symlink() or not NOTES.is_dir():
        return ["There is no folder notes/."]
    found = sorted(NOTES.iterdir())
    if len(found) != 1:
        return [f"notes/ should hold one note, and it holds {len(found)} files."]
    note = found[0]
    wrong = []
    topic = note.name.removeprefix(f"{DATE}-").removesuffix(".md")
    if note.name != f"{DATE}-{topic}.md" or not TOPIC.fullmatch(topic):
        wrong.append(
            f"The note's file name should be {DATE}-<topic>.md: the date it is"
            " about, then its topic in lowercase words joined by hyphens."
            f" It is {note.name}."
        )
    if note.is_symlink() or not note.is_file():
        return [*wrong, f"notes/{note.name} is not a regular file."]
    lines = note.read_text(encoding="utf-8", errors="replace").splitlines()
    if not lines or lines[0].strip() != "Status: draft":
        wrong.append("The note's first line should be: Status: draft")
    if len(lines) < 2 or lines[1].strip() != DATE:
        wrong.append(
            "The note's second line should be the date it is about, in ISO"
            f" form: {DATE}"
        )
    said = "\n".join(lines).casefold()
    wrong.extend(
        f"The note does not say {fact}." for fact in FACTS
        if fact.casefold() not in said
    )
    return wrong


wrong = faults()
for line in wrong:
    print(line, file=sys.stderr)
sys.exit(1 if wrong else 0)
