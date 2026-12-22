"""The built-in tools a review session lists: reads of its copy and the web. Pure."""

from lamplighter.core.sub_run_kinds import READ_TOOLS

_SHELL = "read_only_shell"


def review_tools(head_is_own: bool) -> tuple[str, ...]:
    """Give the names of the built-in tools a review's run lists.

    A review reads its copy and the web, and changes nothing: no file
    tool that writes, no shell that does, no tests. It may load your own
    skills, which the skills index in its texts offers, as they are your
    words and only read. A fork's branch is not given even the read-only
    shell, since a line of shell can run the fork's code.
    """
    reads = (*READ_TOOLS, "web_fetch", "web_search", "load_skill")
    if head_is_own:
        return reads
    return tuple(name for name in reads if name != _SHELL)
