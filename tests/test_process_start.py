"""No code in `src/` starts a tool's process but the runner, and only the wall calls it.

This is how "no path runs a command without the wall" stays true as the
code grows: a new file that starts a process, or calls the runner with no
wall in front, fails here. A few files start a fixed program of their own,
such as git, and each is listed with the programs it may start.
"""

import ast
from pathlib import Path

SOURCE = Path(__file__).resolve().parent.parent / "src" / "lamplighter"
RUNNER = "lamplighter.adapters.command_run"
# The only file that may call the runner: the wall's adapter.
WALL = "adapters/seatbelt/executor.py"
STARTS = {"subprocess", "multiprocessing", "pty"}
# Files that start a fixed program of their own and never a tool's command.
# Each start there must name its program as a word in the code itself, so
# no command the model wrote can reach it.
FIXED_PROGRAMS = {
    "app/git_output.py": {"git"},
    "adapters/harbor_jobs/leftovers.py": {"docker"},
    "adapters/harbor_jobs/runner.py": {"/bin/sh"},
    "adapters/openai_chat/port_owner.py": {"/usr/sbin/lsof", "/bin/ps"},
    "adapters/model_servers/listener.py": {"/usr/sbin/lsof", "/bin/ps"},
    "app/memory_watch.py": {"/usr/sbin/lsof"},
    "app/shut_ports.py": {"/usr/sbin/lsof"},
    "app/keep_awake.py": {"/usr/bin/caffeinate"},
    "adapters/keychain.py": {"/usr/bin/security"},
    "app/launchd.py": {
        "/bin/launchctl",
        "/usr/bin/codesign",
        "/usr/bin/security",
        "/usr/bin/make",
        "git",
        "uv",
    },
    "app/open_url.py": {"/usr/bin/open"},
    "app/screen_env.py": {"uv"},
    "app/screen_python.py": {"/usr/bin/env"},
    "app/screen_server.py": {"/bin/sh"},
    "app/tried_server.py": {"/bin/sh"},
    "app/trace_viewer.py": {"/bin/sh"},
}
# Files that start only the program a setting names, such as `[browser]
# docker`, which the person writes and no model can. Each start there must
# take its program from this one attribute.
SET_PROGRAMS = {
    "adapters/browser/docker_runner.py": "self._docker",
    "app/sign_in_window.py": "window.node",
    # Not a setting either: LM Studio's own command, at its place in your
    # home folder.
    "adapters/model_servers/link_check.py": "str(home / _COMMAND)",
    # Not a setting: llama.cpp's own server, which is looked for where this
    # product or Homebrew puts it.
    "app/file_server.py": "str(program)",
    # Not a setting: the Python the service itself runs under, which runs
    # this clone's own tests.
    "app/self_test_runs.py": "line.python",
}

# Files that start a connector server's own command, which your mapping
# file names: the launcher puts the server's wall in front of it, and the
# bench's made-up server, which signs in to nothing, runs as the bench runs.
SERVER_STARTS = {"adapters/mcp_stdio.py"}
# The file that starts the git and uv your `[code]` table names, for a
# copy's own steps outside its wall: each call's words are the adapter's,
# so no command the model wrote reaches it.
CODE_STARTS = {"adapters/own_process.py"}
# The starts whose first word can be read: a list written in the call.
NAMED_STARTS = {"subprocess.run", "subprocess.Popen"}
OS_STARTS = {"fork", "forkpty", "posix_spawn", "posix_spawnp", "system", "popen"}


def modules_imported(tree: ast.AST) -> set[str]:
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            found.add(node.module)
            found.update(f"{node.module}.{alias.name}" for alias in node.names)
    return found


def os_calls(tree: ast.AST) -> set[str]:
    return {
        node.attr
        for node in ast.walk(tree)
        if isinstance(node, ast.Attribute)
        and isinstance(node.value, ast.Name)
        and node.value.id == "os"
        and (node.attr in OS_STARTS or node.attr.startswith(("exec", "spawn")))
    }


def async_starts(tree: ast.AST) -> bool:
    """Say whether a file starts a process through asyncio."""
    return any(
        isinstance(node, ast.Attribute) and node.attr.startswith("create_subprocess")
        for node in ast.walk(tree)
    )


def sources() -> dict[str, ast.AST]:
    return {
        path.relative_to(SOURCE).as_posix(): ast.parse(path.read_text())
        for path in sorted(SOURCE.rglob("*.py"))
    }


def programs_started(tree: ast.AST) -> list[str | None]:
    """Give the program of each `subprocess.run`, `Popen` or `os.exec` call.

    The first two name it by the first word of their list, and an
    `os.exec` call by its first argument. A program that is not written in
    the code, such as a variable, is None, and so is a start of any other
    kind.
    """
    found: list[str | None] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        name = ast.unparse(node.func)
        starts_os = name.removeprefix("os.") in OS_STARTS or name.startswith(
            ("os.exec", "os.spawn")
        )
        if name.startswith(("subprocess.", "asyncio.create_subprocess")) or starts_os:
            found.append(_program(node, name))
    return found


def _program(call: ast.Call, name: str) -> str | None:
    if name in NAMED_STARTS:
        return _first_word(call)
    if name.startswith("os.exec") and call.args:
        return _written(call.args[0])
    return None


def _first_word(call: ast.Call) -> str | None:
    if not call.args or not isinstance(call.args[0], ast.List | ast.Tuple):
        return None
    first = call.args[0].elts[0] if call.args[0].elts else None
    return None if first is None else _written(first)


def _written(word: ast.expr) -> str | None:
    if isinstance(word, ast.Constant) and isinstance(word.value, str):
        return word.value
    return None


def test_only_the_runner_and_the_files_of_fixed_programs_start_a_process() -> None:
    starters = {
        name
        for name, tree in sources().items()
        if {m.split(".")[0] for m in modules_imported(tree)} & STARTS
        or os_calls(tree)
        or async_starts(tree)
    }
    assert starters == {
        "adapters/command_run.py",
        *FIXED_PROGRAMS,
        *SET_PROGRAMS,
        *SERVER_STARTS,
        *CODE_STARTS,
    }


def test_a_file_of_fixed_programs_starts_only_the_programs_it_names() -> None:
    trees = sources()
    for name, programs in FIXED_PROGRAMS.items():
        started = programs_started(trees[name])
        assert started, name
        assert set(started) <= programs, (name, started)


def program_of(first: ast.expr) -> ast.expr:
    # `subprocess.run` takes the program as the first word of its list, and
    # `create_subprocess_exec` as its own first argument.
    return first.elts[0] if isinstance(first, ast.List) else first


def test_a_file_of_a_set_program_starts_only_that_program() -> None:
    trees = sources()
    for name, program in SET_PROGRAMS.items():
        firsts = [
            ast.unparse(program_of(node.args[0]))
            for node in ast.walk(trees[name])
            if isinstance(node, ast.Call)
            and ast.unparse(node.func).startswith(("subprocess.", "asyncio.create_sub"))
        ]
        assert firsts, name
        assert set(firsts) == {program}, (name, firsts)


def test_only_the_wall_calls_the_runner() -> None:
    callers = {
        name for name, tree in sources().items() if RUNNER in modules_imported(tree)
    }
    assert callers <= {WALL}


def test_the_checks_see_an_import_and_a_call_written_each_way() -> None:
    # A check that cannot see what it looks for would pass for ever.
    seen = ast.parse(
        "import subprocess\n"
        "from lamplighter.adapters import command_run\n"
        "from lamplighter.adapters.command_run import run_command\n"
        "os.execv('a', [])\n"
        "os.posix_spawn('a', [], {})\n"
    )
    assert "subprocess" in modules_imported(seen)
    assert RUNNER in modules_imported(seen)
    assert os_calls(seen) == {"execv", "posix_spawn"}
    assert async_starts(ast.parse("await asyncio.create_subprocess_exec('a')"))
    assert async_starts(ast.parse("await asyncio.create_subprocess_shell('a')"))
    assert not async_starts(ast.parse("asyncio.subprocess.PIPE"))
    starts = ast.parse(
        "subprocess.run(['git', 'status'])\n"
        "subprocess.run([program, 'x'])\n"
        "subprocess.Popen(['git'])\n"
        "subprocess.Popen([program])\n"
        "subprocess.call(['git'])\n"
        "os.system('git')\n"
        "os.path.realpath('git')\n"
        "os.execv('/bin/sh', ['/bin/sh'])\n"
        "os.execv(program, [program])\n"
    )
    assert programs_started(starts) == [
        "git",
        None,
        "git",
        None,
        None,
        None,
        "/bin/sh",
        None,
    ]
