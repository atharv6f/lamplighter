"""The tools a run lists: the provider's, memory's and each offered sub-run's."""

from collections.abc import Sequence

from lamplighter.core.memory_settings import MemorySettings
from lamplighter.core.memory_tools import with_memory
from lamplighter.core.sub_run_kinds import with_sub_runs
from lamplighter.ports import ToolEntry


def run_tools(
    provided: Sequence[ToolEntry],
    memory: MemorySettings | None,
    offered: Sequence[str],
    output_cap: int,
    site_names: Sequence[str],
) -> tuple[ToolEntry, ...]:
    """Give the entries a run lists, by name, before your own descriptions.

    A run, a check of the settings and a rebuilt request all list the
    tools through this, so each sees the same list. Raises ValueError as
    `with_memory` and `with_sub_runs` do, when two tools share a name.
    """
    return with_sub_runs(with_memory(provided, memory), offered, output_cap, site_names)
