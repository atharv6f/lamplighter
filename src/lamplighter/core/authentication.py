"""When a yes takes macOS's own box after the press, as you set it.

What the code calls a strong yes is one that deletes for good, lets a job send by
itself, or gives Lamplighter more power. The setting can ask for the box at every
yes instead, or at none. It moves what a yes takes and nothing else: what is
asked about, and what each question shows, is the same under each choice.
"""

from collections.abc import Mapping, Sequence

from lamplighter.core.mode_in_force import looser
from lamplighter.ports.job_fields import job_from_json
from lamplighter.ports.json_value import JsonValue
from lamplighter.ports.owner_records import Authentication, ConfirmLevel


def level_now(level: ConfirmLevel, asked_at: Authentication) -> ConfirmLevel:
    """Give the level a yes takes now, from the one the code gives it. Pure.

    What needs no yes needs none under any choice.
    """
    if level == "none" or asked_at == "sensitive":
        return level
    return "strong" if asked_at == "all" else "press"


def gives_more(whole: Mapping[str, JsonValue] | None) -> bool:
    """Say whether a plan lets Lamplighter do more from now on. Pure.

    It does when it opens a folder of the Mac, sets up a job that sends by itself, or
    loosens a job. `whole` is what the plan shows: the folder, or the job with the one
    it replaces.
    """
    if whole is None:
        return False
    if "folder" in whole:
        return True
    text = whole.get("job")
    if not isinstance(text, str):
        return False
    after = job_from_json(text)
    replaced = whole.get("replaces")
    if not isinstance(replaced, str):
        return bool(after.sends)
    before = job_from_json(replaced)
    return _some_new(before.sends, after.sends) or looser(
        after.permission_mode, before.permission_mode
    )


def _some_new(before: Sequence[object], after: Sequence[object]) -> bool:
    return any(each not in before for each in after)
