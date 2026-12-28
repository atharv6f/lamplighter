"""The level row of `undo.apply`: how much a yes putting an action back takes.

Files, commands and connector changes are put back on the press itself. A change on
one of Lamplighter's own pages is put back on what its page asks for that: a stricter
setting taken back lets Lamplighter do more, so it takes your touch.
"""

from collections.abc import Mapping
from typing import cast

from lamplighter.core.link.confirm_level import Difference, LevelRow
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_records import ConfirmLevel

PUT_BACK = "put_back"


def as_its_page_asks(difference: Difference, facts: JsonObject) -> ConfirmLevel:
    """Class putting one such change back: by the level its page's act takes."""
    del facts
    return cast(ConfirmLevel, difference.after)


UNDO_LEVELS: Mapping[str, LevelRow] = {"undo.apply": {PUT_BACK: as_its_page_asks}}
