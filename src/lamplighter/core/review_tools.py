"""The built-in tools a review session lists: reads of its copy and the web. Pure."""

from lamplighter.core.sub_run_kinds import READ_TOOLS
from lamplighter.ports import WorkspaceHandle

_SHELL = "read_only_shell"


def review_tools(handle: WorkspaceHandle) -> tuple[str, ...]:
    """Give the names of the built-in tools a run in a review's copy lists.

    A review reads its copy and the web, and changes nothing: no file
    tool that writes, no shell that does, no tests. It may load your own
    skills, which the skills index in its texts offers, as they are your
    words and only read. A fork's branch is not given even the read-only
    shell, since a line of shell can run the fork's code.
    """
    reads = (*READ_TOOLS, "web_fetch", "load_skill")
    if handle.head_is_own:
        return reads
    return tuple(name for name in reads if name != _SHELL)
