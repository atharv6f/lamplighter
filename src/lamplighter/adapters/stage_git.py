"""One call of the stage's git, outside a wall: its environment, options and result.

The git workspace and the repository remote both run git on the stage,
and nothing else makes a call of git outside a wall. Every call reads no config but
the repository's own, runs no hook, no fsmonitor and no attribute file,
and reaches only paths on this Mac.
"""

from collections.abc import Sequence

from lamplighter.adapters.own_process import ProcessEnd, run_own
from lamplighter.ports import Failure

# Git's empty tree. With `attr.tree` set to it, no attribute file in any
# tree, the work tree or the index is read.
EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"

# The options of every call, in this order. Each closes a door: a hook, a
# file monitor, your attribute file, the tree's attribute files, and every
# protocol but `file`.
OPTIONS = (
    "-c",
    "core.hooksPath=/dev/null",
    "-c",
    "core.fsmonitor=false",
    "-c",
    "core.attributesFile=/dev/null",
    "-c",
    f"attr.tree={EMPTY_TREE}",
    "-c",
    "protocol.allow=never",
    "-c",
    "protocol.file.allow=always",
)
# A call past this is stopped, and the method gives `unavailable`.
SECONDS = 300


class StageGit:
    """Runs git with a fixed environment and fixed options. Not a port."""

    def __init__(self, git: str, home: str, path: str, source: str) -> None:
        """Run the git at `git`, with `home` as HOME and `path` as PATH.

        `source` names the adapter that runs it, in each failure.
        """
        self._git = git
        self.source = source
        self._env = {
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": "/dev/null",
            "GIT_ATTR_NOSYSTEM": "1",
            "GIT_TERMINAL_PROMPT": "0",
            "HOME": home,
            "LC_ALL": "C",
            "PATH": path,
        }

    def environment(self) -> dict[str, str]:
        """Give the environment every call runs with."""
        return dict(self._env)

    async def run(
        self, git_dir: str, args: Sequence[str], stdin: bytes | None = None
    ) -> ProcessEnd | Failure:
        """Run `git --git-dir=<git_dir>` with the options and `args`.

        A `-c` among `args` is refused, so no caller can open a door the
        options closed. A call that cannot start, or runs past its time,
        is `unavailable`. A call past its time or cancelled is stopped
        before the method returns or the cancel goes on, even when a
        second cancel comes while it is stopped.
        """
        if "-c" in args:
            raise ValueError("a call of the stage's git may set no option of its own")
        argv = [self._git, f"--git-dir={git_dir}", *OPTIONS, *args]
        return await run_own(
            argv,
            self._env,
            SECONDS,
            f"git {args[0]}",
            stdin=stdin,
            source=self.source,
        )
