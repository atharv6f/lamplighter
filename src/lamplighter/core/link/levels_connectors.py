"""The level row of `connector.set_tool`: how strong a yes switching a tool takes.

A tool switched on gives every later run, a job's with nobody watching
too, a power it did not have: strong. Switched off, it takes the power
away: the request is the press, and it is done at once.
"""

from collections.abc import Mapping

from lamplighter.core.link.confirm_level import LevelRow
from lamplighter.core.link.levels_loop import switched_on_level

CONNECTOR_LEVELS: Mapping[str, LevelRow] = {
    "connector.set_tool": {"on": switched_on_level},
}
