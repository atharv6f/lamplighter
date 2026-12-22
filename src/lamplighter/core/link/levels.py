"""The level rows of every act whose level the service decides, one line per capability.

Each capability's rows live in a file of their own, and are added here in
one line when that capability's handlers are built.
"""

from collections.abc import Mapping

from lamplighter.core.link.confirm_level import LevelRow
from lamplighter.core.link.levels_connectors import CONNECTOR_LEVELS
from lamplighter.core.link.levels_draft import DRAFT_LEVELS
from lamplighter.core.link.levels_job_edit import JOB_EDIT_LEVELS
from lamplighter.core.link.levels_loop import LOOP_LEVELS
from lamplighter.core.link.levels_modes import MODE_LEVELS
from lamplighter.core.link.levels_privacy import PRIVACY_LEVELS
from lamplighter.core.link.levels_repos import REPO_LEVELS
from lamplighter.core.link.levels_reruns import RERUN_LEVELS
from lamplighter.core.link.levels_settings import SETTINGS_LEVELS
from lamplighter.core.link.levels_usage import USAGE_LEVELS

LEVELS: Mapping[str, LevelRow] = {
    **CONNECTOR_LEVELS,
    **DRAFT_LEVELS,
    **JOB_EDIT_LEVELS,
    **LOOP_LEVELS,
    **MODE_LEVELS,
    **PRIVACY_LEVELS,
    **REPO_LEVELS,
    **RERUN_LEVELS,
    **SETTINGS_LEVELS,
    **USAGE_LEVELS,
}
