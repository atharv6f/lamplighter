"""The line recorder: which function lines of the changed files a test ran.

The runner puts this file's folder first on the tests' PYTHONPATH, so
every Python of the run, and each Python it starts, loads it before
anything else. It records only with all three variables set, on Python
3.12 or newer, and only when a monitoring tool id is free. It imports
nothing of the harness, since it runs in the repository's own Python.

Only function bodies count. A module or class body runs once as the file
is imported, so a test that imports a file but calls nothing in it would
look as if it ran every `def`, class and constant line.

Each Python of the run writes its own record as it exits. One that ends
with `os._exit`, as a child forked by `multiprocessing` does, writes
none, so the lines only it ran are not seen.

Every Python of the run loads this file, also when nothing is recorded,
so at the top it imports only what Python has already loaded, and while
the tests run it calls nothing a test may have patched.
"""

import os
import sys

TYPE_CHECKING = False
if TYPE_CHECKING:
    from types import CodeType

# The tree the paths are under, the folder the records go to, and the file
# that lists the paths to watch, one per line.
_ROOT = "LAMPLIGHTER_RECORD_ROOT"
_OUT = "LAMPLIGHTER_RECORD_OUT"
_LIST = "LAMPLIGHTER_RECORD_LIST"
# Ids no tool of Python's own names. A coverage tool or a debugger the
# tests start may then claim its own id as if this recorder were not here.
_FREE_TOOL_IDS = (3, 4)
_NAME = "lamplighter recorder"
# `inspect.CO_OPTIMIZED`, the flag of a function's code, by value: the
# `inspect` module pulls in dozens of others.
_CO_OPTIMIZED = 0x1


def _start() -> None:
    root, out, listed = (os.environ.get(name, "") for name in (_ROOT, _OUT, _LIST))
    if not (root and out and listed) or sys.version_info < (3, 12):
        return
    tool = _free_tool_id()
    if tool is None:
        return
    with open(listed, encoding="utf-8") as lines:
        paths = [line for line in lines.read().splitlines() if line]
    seen: dict[str, set[int]] = {path: set() for path in paths}
    _watch(tool, _names_of(root, paths), seen)
    import atexit

    atexit.register(_write, out, root, seen)


def _free_tool_id() -> int | None:
    for tool in _FREE_TOOL_IDS:
        if sys.monitoring.get_tool(tool) is None:
            sys.monitoring.use_tool_id(tool, _NAME)
            return tool
    return None


def _names_of(root: str, paths: list[str]) -> dict[str, str]:
    """Give each name Python may give a listed file's code, and the listed path.

    The names are worked out now, before any test runs, so the callbacks
    look them up and call nothing a test may have patched, such as
    `os.path.realpath`.
    """
    names: dict[str, str] = {}
    for path in paths:
        joined = os.path.join(root, path)
        names[joined] = names[os.path.realpath(joined)] = path
    return names


def _watch(tool: int, names: dict[str, str], seen: dict[str, set[int]]) -> None:
    """Turn on line events in the watched files' function code, and nowhere else."""
    monitoring = sys.monitoring

    def started(code: "CodeType", offset: int) -> object:
        if code.co_filename in names and code.co_flags & _CO_OPTIMIZED:
            monitoring.set_local_events(tool, code, monitoring.events.LINE)
        # Each code object asks once, so code of other files runs at full
        # speed after its first call.
        return monitoring.DISABLE

    def line(code: "CodeType", number: int) -> object:
        seen[names[code.co_filename]].add(number)
        # One event for a line is enough to say it ran.
        return monitoring.DISABLE

    monitoring.register_callback(tool, monitoring.events.PY_START, started)
    monitoring.register_callback(tool, monitoring.events.LINE, line)
    monitoring.set_events(tool, monitoring.events.PY_START)


def _write(out: str, root: str, seen: dict[str, set[int]]) -> None:
    """Write this process's record under a name no other record has.

    Every listed file is in it, also one this process never imported, so
    a file no test imports still shows its lines as not run.
    """
    import json

    record = {
        path: {
            "lines": _function_lines(os.path.join(root, path)),
            "ran": sorted(seen[path]),
        }
        for path in sorted(seen)
    }
    with os.fdopen(_new_file(out), "w", encoding="utf-8") as written:
        json.dump(record, written)


def _new_file(out: str) -> int:
    # A pid can come back within one run, so a name taken is never written
    # over; the next number is tried.
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
    number = 0
    while True:
        name = os.path.join(out, f"lines-{os.getpid()}-{number}.json")
        try:
            return os.open(name, flags, 0o600)
        except FileExistsError:
            number += 1


def _function_lines(path: str) -> list[int]:
    """Give every line of every function body in the file, less its first line.

    Compiling the file runs none of it. A function's first line, its
    `def` or its first decorator, is where the function starts, and a
    call marks it whether or not the body ran.
    """
    import types

    try:
        with open(path, "rb") as source:
            top = compile(source.read(), path, "exec")
    # A file that is gone or is not valid Python has no lines a test can run.
    except (OSError, SyntaxError, ValueError):
        return []
    found: set[int] = set()
    waiting = [top]
    while waiting:
        code = waiting.pop()
        if code.co_flags & _CO_OPTIMIZED:
            found.update(
                number
                for _, _, number in code.co_lines()
                if number is not None and number != code.co_firstlineno
            )
        waiting.extend(
            item for item in code.co_consts if isinstance(item, types.CodeType)
        )
    return sorted(found)


def _load_hidden() -> None:
    """Run the `sitecustomize` this file hides, if a later folder on the path has one.

    Python loads one module of the name, the first it finds, and a
    Python's own may set up how it imports, so the tests run as they would
    without the recorder. Its source is compiled and run here, which loads
    no module of the import system that Python had not. Only a source file
    is found: a hidden `sitecustomize` that is a package, a lone `.pyc` or
    a compiled module stays hidden.
    """
    here = os.path.dirname(os.path.abspath(__file__))
    for folder in sys.path:
        path = os.path.join(folder or ".", "sitecustomize.py")
        if os.path.abspath(folder or ".") != here and os.path.isfile(path):
            break
    else:
        return
    module = type(sys)("sitecustomize")
    module.__file__ = path
    with open(path, "rb") as source:
        code = compile(source.read(), path, "exec")
    exec(code, module.__dict__)


_start()
_load_hidden()
