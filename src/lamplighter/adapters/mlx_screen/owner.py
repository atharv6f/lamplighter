"""Says whether the program on a port is the screen server a run must send to. Pure."""

import os
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class WantedServer:
    """The server a screen sends to: its program's folder, its base and its adapter.

    Each is an absolute path with `~` written out. `adapter` is None for the
    base alone, which only the training commands score with.
    """

    server_dir: str
    base: str
    adapter: str | None


def matches(command_line: str, wanted: WantedServer) -> bool:
    """Say whether a listener's command line is the wanted screen server.

    It is when its first word is a path inside the server's folder, it
    names the base after `--model`, and it names the adapter after
    `--adapter-path`, or, for the base alone, has no `--adapter-path`. The
    line is split on spaces, as `ps -o args=` gives it: paths under the
    screen's folder are hashes and hold none.
    """
    words = command_line.split()
    if not words or not runs_from(words[0], wanted.server_dir):
        return False
    if _after(words, "--model") != [wanted.base]:
        return False
    adapters = _after(words, "--adapter-path")
    return adapters == ([] if wanted.adapter is None else [wanted.adapter])


def runs_from(program: str, server_dir: str) -> bool:
    """Say whether a program's path is inside the server's folder."""
    path = os.path.normpath(program)
    return os.path.isabs(path) and path.startswith(server_dir + os.sep)


def _after(words: list[str], flag: str) -> list[str]:
    # Every word that follows the flag, so a flag given twice is seen twice,
    # and a flag at the end is seen with nothing after it.
    following = [*words[1:], ""]
    return [following[at] for at, word in enumerate(words) if word == flag]
