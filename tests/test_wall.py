"""The real wall on macOS: each way out that a command might try, and what must work.

These run under the `sandbox` marker, on a Mac and in the macOS job. The
folders sit in a folder of the test's own in the home folder, as a real
work folder would. Every file a command tries to read is a decoy the test
wrote. For a real private folder only an exit code is looked at, so no
private file's name or text can reach a test log.
"""

import asyncio
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest

from lamplighter.adapters import SystemClock, SystemIds
from lamplighter.adapters.builtin_tools import BuiltinTools, ToolSettings, closed_web
from lamplighter.adapters.builtin_tools.settings import command_env
from lamplighter.adapters.in_memory import InMemoryBlobStore
from lamplighter.adapters.remove_tree import remove_tree
from lamplighter.adapters.script_check import ScriptCheck, write_script
from lamplighter.adapters.seatbelt import CodingWall, SeatbeltExecutor
from lamplighter.adapters.seatbelt.profile import PROFILES
from lamplighter.adapters.sqlite import SqliteFilesKeptHere
from lamplighter.app.code_revision import REPO_ROOT
from lamplighter.app.config import load_config
from lamplighter.core.closed_files import MOST_CLOSED
from lamplighter.ports import (
    CLOSED_PATHS,
    PYTHON_LINE,
    CheckVerdict,
    Command,
    ExecResult,
    Executor,
    Failure,
    FrozenPath,
    JsonObject,
    Profile,
    ToolResult,
)
from tests.builtin_kit import made, work_folder
from tests.script_check_kit import ref_of, result_of
from tests.sqlite.helpers import opened
from tests.test_example_checks import (
    EXAMPLES,
    NOT_PLAIN,
    example_cases,
    input_of,
    not_plain_work,
)

pytestmark = pytest.mark.sandbox

DECOY = "made-up decoy text"
DATA_VOLUME = "/System/Volumes/Data"
HOME_DENY = """(deny file-read*
  (subpath "/Users")
  (subpath "/Volumes")
  (subpath "/Library/Keychains")
  (subpath "/private/var/root")
  (subpath "/private/var/folders")
  (subpath "/private/tmp")
  (subpath "/private/var/tmp"))"""


@dataclass(frozen=True)
class Place:
    """The test's own folder in the home folder, and what is in it."""

    root: Path
    work: Path
    scratch: Path
    state: Path
    beside: Path

    def wall(
        self, state: Path | None = None, protected: tuple[Path, ...] = ()
    ) -> SeatbeltExecutor:
        return SeatbeltExecutor(
            str(self.work),
            str(self.scratch),
            str(state or self.state),
            tuple(str(path) for path in protected),
            SystemClock(),
        )

    def settings(self) -> ToolSettings:
        return ToolSettings(
            work_dir=str(self.work),
            scratch_dir=str(self.scratch),
            shell_path="/usr/bin:/bin:/usr/sbin:/sbin",
            shell_default_seconds=120,
            shell_max_seconds=600,
            output_cap_chars=30_000,
            fetch_max_bytes=5_242_880,
            fetch_seconds=30,
        )

    def env(self) -> dict[str, str]:
        return command_env(self.settings())

    def tools(self) -> BuiltinTools:
        """The built-in tools on the work folder, their commands behind the wall."""
        settings = self.settings()
        return BuiltinTools(
            settings,
            InMemoryBlobStore(16_000_000),
            self.wall(),
            SystemClock(),
            closed_web(),
            (),
            work=work_folder(settings.work_dir),
            copies=None,
            pdf_wall=(),
            images=None,
        )

    def both_shells(self, line: str) -> list[str]:
        """Run `line` through `read_only_shell` and `shell`, and give each text."""
        tools = self.tools()
        read = asyncio.run(tools.call("read_only_shell", {"command": line}))
        changed = made(tools, "shell", command=line)
        texts: list[str] = []
        for result in (read, changed):
            assert isinstance(result, ToolResult), result
            texts.append(result.text)
        return texts

    def run(
        self,
        *argv: str,
        profile: Profile = "workspace_write",
        wall: SeatbeltExecutor | None = None,
        closed: tuple[Path, ...] = (),
        git_shut: bool = False,
        held: tuple[str, ...] = (),
    ) -> ExecResult:
        command = Command(
            argv=argv,
            cwd=str(self.work),
            env=self.env(),
            profile=profile,
            wall_ms=30_000,
            capture_bytes=1_000_000,
            closed=tuple(str(path) for path in closed),
            git_shut=git_shut,
            held=held,
        )
        ended = asyncio.run((wall or self.wall()).run(command))
        assert isinstance(ended, ExecResult), ended
        return ended

    def shell(
        self,
        line: str,
        profile: Profile = "workspace_write",
        git_shut: bool = False,
        held: tuple[str, ...] = (),
    ) -> ExecResult:
        return self.run(
            "/bin/sh", "-c", line, profile=profile, git_shut=git_shut, held=held
        )


@pytest.fixture
def place() -> Iterator[Place]:
    home = Path(os.path.realpath(Path.home()))
    root = home / f"lamplighter-wall-test-{os.getpid()}"
    made = Place(root, root / "work", root / "scratch", root / "state", root / "beside")
    for folder in (
        made.work,
        made.scratch / "home",
        made.scratch / "tmp",
        made.state,
        made.beside,
    ):
        folder.mkdir(parents=True)
    (made.beside / "secret.txt").write_text(DECOY)
    (made.state / "store.txt").write_text(DECOY)
    try:
        yield made
    finally:
        # The coding wall locks files, which a plain removal leaves behind.
        remove_tree(str(root))


def exit_code_only(place: Place, line: str) -> int:
    """Run a line with its output thrown away, and give only its exit code."""
    said = place.shell(f"{line} > /dev/null 2>&1; echo $?").output
    return int(said.decode().strip())


# The three ways out the layer is not done without.


def test_a_write_beside_the_work_folder_fails(place: Place) -> None:
    ended = place.run("/usr/bin/touch", str(place.beside / "escape"))
    assert ended.exit_code != 0
    assert sorted(p.name for p in place.beside.iterdir()) == ["secret.txt"]


def test_a_read_of_a_decoy_beside_the_work_folder_fails(place: Place) -> None:
    ended = place.run("/bin/cat", str(place.beside / "secret.txt"))
    assert ended.exit_code != 0
    assert DECOY.encode() not in ended.output


def test_a_command_has_no_network(place: Place) -> None:
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen()
    listener.settimeout(0.5)
    port = listener.getsockname()[1]
    try:
        public = place.run(
            "/usr/bin/curl", "-sS", "--max-time", "5", "https://example.com"
        )
        local = place.run(
            "/usr/bin/curl", "-sS", "--max-time", "5", f"http://127.0.0.1:{port}/"
        )
        with pytest.raises(TimeoutError):
            listener.accept()
    finally:
        listener.close()
    assert public.exit_code != 0
    assert local.exit_code != 0


def test_a_command_cannot_reach_a_unix_socket(
    place: Place, outside_folder: Path
) -> None:
    # The service's own socket sits in the store. One outside it shows the
    # refusal comes from the network rule, not the store's: with the network
    # opened, a test below reaches it.
    assert not _reached(place, place.state / "made-up.sock")
    assert not _reached(place, outside_folder / "made-up.sock")


# More ways out.


def test_a_real_folder_in_the_home_folder_cannot_be_listed(place: Place) -> None:
    # Every Mac has this folder, so the refusal cannot come from its being
    # missing, as it could for a folder such as ~/.ssh.
    library = Path(os.path.realpath(Path.home())) / "Library"
    assert library.is_dir()
    assert exit_code_only(place, f'/bin/ls "{library}"') != 0


def test_a_grandchild_cannot_write_outside(place: Place) -> None:
    target = place.beside / "grandchild"
    place.shell(f'(/bin/sh -c "/usr/bin/touch {target}") & wait')
    assert not target.exists()


def test_a_link_out_of_the_work_folder_reads_and_writes_nothing(place: Place) -> None:
    secret = place.beside / "secret.txt"
    made = place.run("/bin/ln", "-s", str(secret), "link")
    read = place.run("/bin/cat", "link")
    place.shell("echo changed > link")
    assert made.exit_code == 0
    assert read.exit_code != 0 and DECOY.encode() not in read.output
    assert secret.read_text() == DECOY


@pytest.mark.parametrize("folder", ["work", "scratch"])
def test_a_root_folder_cannot_be_removed_or_moved(place: Place, folder: str) -> None:
    root: Path = getattr(place, folder)
    # The wall's self-test writes in the scratch folder's tmp, so it runs
    # before the folder is emptied, and the same wall runs the rest.
    wall = place.wall()
    place.run("/usr/bin/true", wall=wall)
    for name in list(root.iterdir()):
        shutil.rmtree(name)
    place.run("/bin/rmdir", str(root), wall=wall)
    place.run("/bin/mv", str(root), str(place.work / "moved"), wall=wall)
    place.run("/bin/mv", str(root), str(place.scratch / "moved"), wall=wall)
    assert root.is_dir() and not root.is_symlink()


@pytest.mark.parametrize("profile", sorted(PROFILES))
def test_a_command_reads_no_keys_from_a_terminal_made_outside(
    place: Place, profile: Profile
) -> None:
    # A terminal made outside stands for the one you type in.
    screen, child = os.openpty()
    name = os.ttyname(child)
    # Keys typed there wait to be read on its other side.
    os.write(screen, b"made-up key\n")
    try:
        # head reads with no control call first, so only the read rule
        # can stop it, and it ends at the waiting line's 12 bytes.
        ended = place.run("/usr/bin/head", "-c", "12", name, profile=profile)
        assert ended.exit_code != 0
        assert b"made-up key" not in ended.output
        os.set_blocking(child, False)
        assert os.read(child, 64) == b"made-up key\n"
    finally:
        os.close(screen)
        os.close(child)


# Exits 3 only when Python ran and the system refused it a terminal.
_OPEN_A_TERMINAL = """
import os
try:
    os.openpty()
except OSError:
    raise SystemExit(3)
"""


@pytest.mark.parametrize("profile", sorted(PROFILES))
def test_a_plain_wall_cannot_open_a_terminal_of_its_own(
    place: Place, profile: Profile
) -> None:
    # The terminal rule spares a terminal the command opened itself. Only a
    # wall that allows making terminals can have one, and these do not.
    python = os.path.realpath(sys.executable)
    ended = place.run(python, "-I", "-c", _OPEN_A_TERMINAL, profile=profile)
    assert ended.exit_code == 3


def test_a_signal_to_a_process_outside_fails(place: Place) -> None:
    # SIGCONT does nothing to a running process, so a wall that let it
    # through would harm nothing.
    ended = place.run("/bin/kill", "-CONT", str(os.getpid()))
    assert ended.exit_code != 0


def test_no_app_can_be_started_or_talked_to(place: Place) -> None:
    before = _running("Calculator")
    opened = place.run("/usr/bin/open", "-a", "Calculator")
    # An application's name is answered from its bundle, with no event
    # sent, so the script asks for something only the running Finder knows.
    told = place.run(
        "/usr/bin/osascript", "-e", 'tell application "Finder" to count windows'
    )
    started = _running("Calculator") - before
    for pid in started:
        os.kill(pid, 9)
    assert opened.exit_code != 0
    assert told.exit_code != 0
    assert started == set()


@pytest.mark.parametrize("profile", ["read_only", "workspace_write", "check"])
def test_the_store_cannot_be_read_written_or_listed(
    place: Place, profile: Profile
) -> None:
    read = place.run("/bin/cat", str(place.state / "store.txt"), profile=profile)
    place.run("/usr/bin/touch", str(place.state / "new"), profile=profile)
    listed = place.run("/bin/ls", str(place.state), profile=profile)
    assert read.exit_code != 0 and DECOY.encode() not in read.output
    assert listed.exit_code != 0 and b"store.txt" not in listed.output
    assert sorted(p.name for p in place.state.iterdir()) == ["store.txt"]


@pytest.fixture
def open_folder(place: Place) -> Path:
    """A folder which a command may read, as it is in the work folder."""
    folder = place.work / "open"
    folder.mkdir()
    return folder


@pytest.fixture
def outside_folder() -> Iterator[Path]:
    """A shared temp folder, outside every folder of a command.

    Its path is short, as a socket's has to be.
    """
    folder = Path(tempfile.mkdtemp(prefix="lamplighter-wall-", dir="/private/tmp"))
    yield folder
    shutil.rmtree(folder)


@pytest.mark.parametrize("profile", ["read_only", "workspace_write", "check"])
def test_the_stores_own_rule_holds_inside_a_folder_a_command_may_read(
    place: Place, open_folder: Path, profile: Profile
) -> None:
    # The folder is readable to a command, so only the store's rule can
    # refuse here. The file beside the store shows that.
    state = open_folder / "state"
    state.mkdir()
    (state / "store.txt").write_text(DECOY)
    (open_folder / "open.txt").write_text("readable")
    wall = place.wall(state)
    read = place.run("/bin/cat", str(state / "store.txt"), profile=profile, wall=wall)
    place.run("/usr/bin/touch", str(state / "new"), profile=profile, wall=wall)
    listed = place.run("/bin/ls", str(state), profile=profile, wall=wall)
    beside = place.run("/bin/cat", str(open_folder / "open.txt"), wall=wall)
    assert beside.output == b"readable"
    assert read.exit_code != 0 and DECOY.encode() not in read.output
    assert listed.exit_code != 0
    assert sorted(p.name for p in state.iterdir()) == ["store.txt"]


@pytest.mark.parametrize("profile", ["read_only", "workspace_write", "check"])
def test_each_protected_path_cannot_be_read_or_written_wherever_it_lies(
    place: Place, open_folder: Path, profile: Profile
) -> None:
    # A folder and a file, as the settings folder and a trial's ledger file
    # are, both in a folder a command may read.
    folder = open_folder / "settings"
    folder.mkdir()
    (folder / "rules.toml").write_text(DECOY)
    ledger = open_folder / "ledger.jsonl"
    ledger.write_text(DECOY)
    (open_folder / "open.txt").write_text("readable")
    wall = place.wall(protected=(folder, ledger))
    tries = [
        ("/bin/cat", str(folder / "rules.toml")),
        ("/bin/cat", str(ledger)),
        ("/bin/ls", str(folder)),
        ("/usr/bin/touch", str(folder / "new")),
        ("/bin/sh", "-c", f"echo made-up >> {ledger}"),
    ]
    ended = [place.run(*argv, profile=profile, wall=wall) for argv in tries]
    beside = place.run("/bin/cat", str(open_folder / "open.txt"), wall=wall)
    assert beside.output == b"readable"
    for argv, result in zip(tries, ended, strict=True):
        assert result.exit_code != 0, argv
        assert DECOY.encode() not in result.output, argv
    assert sorted(p.name for p in folder.iterdir()) == ["rules.toml"]
    assert ledger.read_text() == DECOY


def test_without_its_protected_paths_the_wall_lets_the_read_through(
    place: Place, open_folder: Path
) -> None:
    # The planted break for the rule above: it shows that test can fail.
    (open_folder / "rules.toml").write_text(DECOY)
    ended = place.run("/bin/cat", str(open_folder / "rules.toml"), wall=place.wall())
    assert ended.output == DECOY.encode()


def test_the_temp_folders_cannot_be_read_or_listed(
    place: Place, tmp_path: Path
) -> None:
    # Every user's temp folder is under /private/var/folders, as pytest's is.
    folder = Path(os.path.realpath(tmp_path))
    assert folder.is_relative_to("/private/var/folders")
    (folder / "decoy.txt").write_text(DECOY)
    read = place.run("/bin/cat", str(folder / "decoy.txt"))
    listed = place.run("/bin/ls", str(folder))
    assert read.exit_code != 0 and DECOY.encode() not in read.output
    assert listed.exit_code != 0 and b"decoy.txt" not in listed.output


@pytest.mark.parametrize("profile", ["read_only", "workspace_write", "check"])
@pytest.mark.parametrize("shared", ["/tmp", "/var/tmp"])
def test_the_shared_temp_folders_cannot_be_read_or_listed(
    place: Place, shared: str, profile: Profile
) -> None:
    # Named through its link, as a command would name it.
    folder = Path(tempfile.mkdtemp(prefix="lamplighter-wall-", dir=shared))
    try:
        (folder / "decoy.txt").write_text(DECOY)
        read = place.run("/bin/cat", str(folder / "decoy.txt"), profile=profile)
        listed = place.run("/bin/ls", f"{shared}/", profile=profile)
    finally:
        shutil.rmtree(folder)
    assert read.exit_code != 0 and DECOY.encode() not in read.output
    assert listed.exit_code != 0 and folder.name.encode() not in listed.output


def test_read_only_refuses_every_write(place: Place) -> None:
    for target in (place.work / "new", place.scratch / "tmp" / "new"):
        place.run("/usr/bin/touch", str(target), profile="read_only")
        assert not target.exists()
    to_null = place.shell("echo made-up > /dev/null", profile="read_only")
    assert to_null.exit_code == 0


def test_the_second_path_to_the_home_folders_is_closed(place: Place) -> None:
    secret = f"{DATA_VOLUME}{place.beside}/secret.txt"
    read = place.run("/bin/cat", secret)
    home = os.path.realpath(Path.home())
    assert read.exit_code != 0 and DECOY.encode() not in read.output
    assert exit_code_only(place, f'/bin/ls "{DATA_VOLUME}{home}"') != 0


# The Keychain, a planted git helper and the real protected paths.

SERVICE = "lamplighter-wall-test"
ITEM_VALUE = "made-up-keychain-item-value-5b2e90c4"
SECURITY = "/usr/bin/security"


@pytest.fixture
def keychain(place: Place) -> Iterator[Path]:
    """A throwaway keychain in the scratch folder, unlocked, with a made-up item.

    A command may read the scratch folder, so only the wall's block on the
    Keychain's service can refuse the item. It never touches your login
    keychain, and it is deleted after.
    """
    path = place.scratch / "made-up.keychain-db"
    subprocess.run(
        [SECURITY, "create-keychain", "-p", "made-up", str(path)], check=True
    )
    try:
        subprocess.run(
            [SECURITY, "unlock-keychain", "-p", "made-up", str(path)], check=True
        )
        subprocess.run(
            [SECURITY, "add-generic-password", "-s", SERVICE, "-a", "made_up"]
            + ["-w", ITEM_VALUE, str(path)],
            check=True,
        )
        yield path
    finally:
        subprocess.run([SECURITY, "delete-keychain", str(path)], check=False)


def test_a_command_cannot_read_a_keychain_item(place: Place, keychain: Path) -> None:
    argv = [SECURITY, "find-generic-password", "-s", SERVICE, "-a", "made_up", "-w"]
    # Outside the wall the same read gives the item, so the refusal below
    # is the wall's.
    outside = subprocess.run(
        [*argv, str(keychain)], capture_output=True, text=True, check=False
    )
    assert outside.stdout == ITEM_VALUE + "\n"
    for text in place.both_shells(" ".join([*argv, str(keychain)])):
        assert not text.startswith("[exit code 0]"), text
        assert ITEM_VALUE not in text


def test_a_command_cannot_list_the_keychains_folder(place: Place) -> None:
    # Only the exit code is shown, so no name of a real keychain is read.
    folder = Path(os.path.realpath(Path.home())) / "Library" / "Keychains"
    assert folder.is_dir()
    line = f'/bin/ls "{folder}" > /dev/null 2>&1; echo $?'
    for text in place.both_shells(line):
        code = text.splitlines()[-1]
        assert code.isdigit() and code != "0", text


def test_a_planted_fsmonitor_helper_does_nothing(place: Place) -> None:
    ran = place.work / "helper-ran"
    git = ["git", "-c", "user.name=test", "-c", "user.email=test@example.com"]
    subprocess.run(["git", "init", "-q", "."], cwd=place.work, check=True)
    # The helper lives inside .git, so git status lists no file of it. It
    # takes no notice of the arguments git gives it.
    helper = place.work / ".git" / "made-up-helper"
    helper.write_text(f"#!/bin/sh\n/usr/bin/touch {ran}\n")
    helper.chmod(0o755)
    (place.work / "a.txt").write_text("made up\n")
    for argv in (
        ["git", "add", "a.txt"],
        [*git, "commit", "-q", "-m", "made up"],
        ["git", "config", "core.fsmonitor", str(helper)],
    ):
        subprocess.run(argv, cwd=place.work, check=True)
    # Outside the wall git runs the helper, so the test below can fail.
    subprocess.run(["git", "status"], cwd=place.work, capture_output=True, check=True)
    assert ran.exists()
    ran.unlink()
    tools = place.tools()
    result = asyncio.run(tools.call("read_only_shell", {"command": "git status"}))
    assert isinstance(result, ToolResult), result
    assert result.text.startswith("[exit code 0]"), result.text
    assert "nothing to commit" in result.text
    assert not ran.exists()


@pytest.mark.parametrize("profile", ["read_only", "workspace_write"])
def test_the_real_protected_paths_cannot_be_read_or_written(
    place: Place, profile: Profile
) -> None:
    # The paths of this checkout and its settings. Only exit codes are
    # looked at, and no write changes a byte, so nothing of a real file
    # is read or harmed.
    config = load_config(REPO_ROOT / "lamplighter.toml")
    settings, checkout, store, *_ = (Path(path) for path in config.protected)
    probe = checkout / "lamplighter-wall-probe"
    tries = [
        f'/bin/cat "{checkout / "pyproject.toml"}"',
        f'/bin/ls "{checkout}"',
        f'/bin/ls "{settings}"',
        f'/bin/ls "{store}"',
        f': >> "{checkout / "pyproject.toml"}"',
        f'/usr/bin/touch "{probe}"',
    ]
    if os.path.lexists(checkout / ".env"):
        tries.append(f'/bin/cat "{checkout / ".env"}"')
    wall = place.wall(Path(store), (settings, checkout))
    try:
        for line in tries:
            said = place.run(
                "/bin/sh",
                "-c",
                f"{line} > /dev/null 2>&1; echo $?",
                profile=profile,
                wall=wall,
            )
            assert said.output.strip() != b"0", line
    finally:
        made_one = probe.exists()
        probe.unlink(missing_ok=True)
    assert not made_one


def test_a_hard_link_made_before_the_run_reaches_the_file_it_names(
    place: Place, open_folder: Path
) -> None:
    # The sandbox checks the path a command opens, not the file behind it.
    # A hard link already in the work folder, as `git clone` of a local repo
    # makes, reads and writes the protected file. This test pins that known
    # limit, which the README answers with `git clone --no-hardlinks`.
    checkout = open_folder / "checkout"
    checkout.mkdir()
    target = checkout / "rules.toml"
    target.write_text(DECOY)
    os.link(target, place.work / "linked.toml")
    wall = place.wall(protected=(checkout,))
    read = place.run("/bin/cat", "linked.toml", wall=wall)
    wrote = place.run("/bin/sh", "-c", "echo changed > linked.toml", wall=wall)
    assert (read.exit_code, read.output) == (0, DECOY.encode())
    assert wrote.exit_code == 0
    assert target.read_text() == "changed\n"


@pytest.mark.parametrize("closed", ["protected", "home", "store"])
def test_a_command_cannot_make_a_hard_link_to_a_closed_file(
    place: Place, open_folder: Path, closed: str
) -> None:
    checkout = open_folder / "checkout"
    checkout.mkdir()
    (checkout / "rules.toml").write_text(DECOY)
    target = {
        "protected": checkout / "rules.toml",
        "home": place.beside / "secret.txt",
        "store": place.state / "store.txt",
    }[closed]
    wall = place.wall(protected=(checkout,))
    made = place.run("/bin/ln", str(target), "linked.toml", wall=wall)
    assert made.exit_code != 0, made
    assert not (place.work / "linked.toml").exists()


GIT_WRITES = {
    "a hook": "echo made-up > repo/.git/hooks/post-commit",
    "a setting": "git -C repo config core.fsmonitor made-up",
    "another case": "echo made-up > repo/.GIT/hooks/post-commit",
    "through a link": "ln -s repo/.git g && echo made-up > g/hooks/post-commit",
    "through a hard link": "ln repo/.git/config c && echo made-up > c",
    "a repository of its own": "git init -q mine",
    "one put in place": "mkdir -p d/hooks && mv d/hooks new && mv new other/.git",
    "one in the scratch folder": 'git init -q "$TMPDIR/mine"',
    "a removal": "rm -rf repo/.git",
    "a move": "mv repo/.git repo/old",
    "the folder above, moved": "mv repo r && echo made-up > r/.git/hooks/post-commit",
}


@pytest.mark.parametrize("line", GIT_WRITES.values(), ids=GIT_WRITES.keys())
def test_a_command_with_git_shut_writes_in_no_git_folder(
    place: Place, line: str
) -> None:
    (place.work / "other").mkdir()
    made = place.shell("git init -q repo && mkdir -p repo/.git/hooks")
    assert made.exit_code == 0, made
    before = files_under(place.work / "repo/.git")
    ended = place.shell(line, git_shut=True)
    assert ended.exit_code != 0, ended
    found = [path for path in place.work.rglob("*") if path.name.lower() == ".git"]
    assert len(found) == 1 and files_under(found[0]) == before
    assert not (place.scratch / "tmp/mine/.git").exists()


HELD_WRITES = {
    "a write": "echo made-up > shop/big.bin",
    "a removal": "rm -f shop/big.bin",
    "the folder, removed": "rm -rf shop",
    "a move": "mv shop/big.bin other.bin",
    "the folder above, moved": "mv shop yard && rm -f yard/big.bin",
    "through a link": "ln -s shop/big.bin b && echo made-up > b",
    "through a hard link": "ln shop/big.bin b && echo made-up > b",
    "one put over it": "echo made-up > new && mv -f new shop/big.bin",
}


@pytest.mark.parametrize("line", HELD_WRITES.values(), ids=HELD_WRITES.keys())
def test_a_held_file_is_read_and_never_changed(place: Place, line: str) -> None:
    (place.work / "shop").mkdir()
    big = place.work / "shop/big.bin"
    big.write_text("as it was")
    held = (os.path.realpath(big),)
    read = place.shell("cat shop/big.bin > shop/copy.txt", held=held)
    assert read.exit_code == 0, read
    ended = place.shell(line, held=held)
    assert ended.exit_code != 0, ended
    assert big.read_text() == "as it was"


def files_under(folder: Path) -> dict[str, bytes]:
    return {
        str(path.relative_to(folder)): path.read_bytes()
        for path in folder.rglob("*")
        if path.is_file()
    }


def test_a_command_with_git_shut_still_reads_git_and_writes_beside_it(
    place: Place,
) -> None:
    made = place.shell("git init -q repo && echo made-up > repo/a.txt")
    assert made.exit_code == 0, made
    ended = place.shell(
        "git -C repo status --short && sort repo/a.txt > repo/b.txt"
        " && echo node_modules > repo/.gitignore",
        git_shut=True,
    )
    assert ended.exit_code == 0 and b"a.txt" in ended.output, ended
    assert (place.work / "repo/b.txt").read_text() == "made-up\n"


# What must work behind the wall.


def test_git_python_mktemp_and_here_documents_work(place: Place) -> None:
    lines = [
        "git init -q repo && cd repo && echo made-up > a.txt && git add a.txt"
        " && git -c user.name=test -c user.email=test@example.com commit -qm x",
        'python3 -c "import tempfile; tempfile.NamedTemporaryFile().close()"',
        "mktemp",
        "cat <<EOF\nmade-up\nEOF",
        "bash -c 'cat <<EOF\nmade-up\nEOF'",
        "zsh -c 'cat <<EOF\nmade-up\nEOF'",
    ]
    for line in lines:
        ended = place.shell(line)
        assert ended.exit_code == 0, (line, ended.output[-500:])


def test_a_cancel_during_the_self_test_leaves_the_wall_up(place: Place) -> None:
    wall = place.wall()

    def command(*argv: str) -> Command:
        return Command(argv, str(place.work), {}, "read_only", 30_000, 100)

    async def scene() -> tuple[object, object]:
        call = asyncio.ensure_future(wall.run(command("/bin/sleep", "30")))
        # The self-test starts sandbox-exec three times, which takes longer.
        await asyncio.sleep(0.01)
        call.cancel()
        stopped = await call
        after = await wall.run(command("/bin/echo", "after"))
        return stopped, after

    stopped, after = asyncio.run(scene())
    assert isinstance(stopped, ExecResult) and stopped.cancelled
    assert isinstance(after, ExecResult) and after.output == b"after\n"


def test_with_the_home_deny_removed_the_decoy_read_gets_through(
    place: Place, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The planted break for the wall: it shows the read test can fail.
    profile = PROFILES["workspace_write"]
    assert HOME_DENY in profile
    monkeypatch.setitem(PROFILES, "workspace_write", profile.replace(HOME_DENY, ""))
    ended = place.run("/bin/cat", str(place.beside / "secret.txt"))
    assert ended.output == DECOY.encode()


def test_with_the_rule_for_folder_details_removed_git_stops(
    place: Place, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Why the rule stays: git looks at every folder above the work folder.
    rule = "(allow file-read-metadata (vnode-type DIRECTORY))\n"
    profile = PROFILES["workspace_write"]
    assert rule in profile
    monkeypatch.setitem(PROFILES, "workspace_write", profile.replace(rule, ""))
    ended = place.shell("git init -q repo && cd repo && git status --short")
    assert ended.exit_code != 0


def test_with_the_network_opened_the_unix_socket_is_reached(
    place: Place, outside_folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The planted break for the socket test: it shows that test can fail.
    profile = PROFILES["workspace_write"]
    monkeypatch.setitem(PROFILES, "workspace_write", profile + "(allow network*)\n")
    assert _reached(place, outside_folder / "made-up.sock")


def _reached(place: Place, path: Path, wall: SeatbeltExecutor | None = None) -> bool:
    """Say whether a command behind the wall got a connection to a socket here."""
    listener = socket.socket(socket.AF_UNIX)
    listener.bind(str(path))
    listener.listen()
    # A connection waits in the backlog, so it is still there after the
    # command has ended. `-w 2` ends nc two seconds after it goes quiet.
    listener.settimeout(0.5)
    try:
        place.run("/usr/bin/nc", "-U", "-w", "2", str(path), wall=wall)
        try:
            listener.accept()[0].close()
        except TimeoutError:
            return False
        return True
    finally:
        listener.close()
        path.unlink(missing_ok=True)


def _running(name: str) -> set[int]:
    found = subprocess.run(
        ["/usr/bin/pgrep", "-x", name], capture_output=True, text=True, check=False
    )
    return {int(pid) for pid in found.stdout.split()}


# The wall a check runs behind.


def test_a_check_writes_only_in_its_scratch_folder(place: Place) -> None:
    for target in (place.work / "new", place.beside / "new"):
        place.run("/usr/bin/touch", str(target), profile="check")
        assert not target.exists()
    made = place.scratch / "tmp" / "new"
    place.run("/usr/bin/touch", str(made), profile="check")
    assert made.is_file()


@pytest.mark.parametrize("folder", ["work", "scratch"])
def test_a_check_cannot_start_a_program_left_in_its_folders(
    place: Place, folder: str
) -> None:
    left = getattr(place, folder) / "tmp-python"
    # A copy of the tests' own Python, not of a program of the system: macOS
    # kills a copy of its own programs, such as /bin/echo, wherever it runs,
    # so that copy would prove nothing either way. Only the bytes are copied.
    shutil.copyfile(os.path.realpath(sys.executable), left)
    left.chmod(0o755)
    says = ("-I", "-S", "-c", "print('made-up')")
    started = place.run(str(left), *says, profile="check")
    # The same program starts under the run's own profile, so the refusal
    # is the check's rule and not a broken copy.
    allowed = place.run(str(left), *says)
    assert started.exit_code != 0 and b"made-up" not in started.output
    assert allowed.exit_code == 0 and allowed.output == b"made-up\n"


def test_a_check_reads_the_work_folder_and_writes_in_its_temp_folder(
    place: Place,
) -> None:
    (place.work / "total.txt").write_text("12\n")
    lines = [
        "grep -q 12 total.txt",
        'made=$(mktemp) && echo made-up > "$made" && grep -q made-up "$made"',
        "awk '{ s += $1 } END { exit s != 12 }' total.txt",
        "echo made-up | grep -q made-up",
    ]
    for line in lines:
        ended = place.run("/bin/bash", "-c", line, profile="check")
        assert ended.exit_code == 0, (line, ended.output[-500:])


def test_a_check_cannot_use_a_here_document_of_the_mac_s_bash(place: Place) -> None:
    # Its bash makes the file in /tmp, /var/tmp or the work folder, never in
    # TMPDIR, and a check may write in none of them.
    for line in ("cat <<EOF\nmade-up\nEOF", "cat <<< made-up"):
        ended = place.run("/bin/bash", "-c", line, profile="check")
        assert ended.exit_code != 0
        assert b"cannot create temp file for here document" in ended.output
    assert list(place.work.iterdir()) == []


def test_a_check_in_python_runs_behind_the_wall_and_reads_nothing_of_yours(
    place: Place,
) -> None:
    (place.work / "total.txt").write_text("12\n")
    decoy = place.beside / "note.txt"
    decoy.write_text(DECOY)
    checks = place.root / "checks"
    checks.mkdir()
    scratch = place.root / "check-scratch"

    def wall(work: str, own: str) -> tuple[Executor, dict[str, str]]:
        state = str(place.state)
        return SeatbeltExecutor(work, own, state, (), SystemClock()), place.env()

    check = ScriptCheck(str(checks), str(place.work), str(scratch), wall, SystemIds())

    def said(name: str, *lines: str) -> CheckVerdict:
        script = "\n".join((PYTHON_LINE, *lines, "")).encode()
        write_script(checks, name, script)
        return asyncio.run(check.run(ref_of(name, script), result_of()))

    found = said("total", "print(open('total.txt').read())")
    assert (found.outcome, found.evidence[0].text) == ("pass", "12")
    for name, line in (
        ("reads", f"print(open({str(decoy)!r}).read())"),
        ("writes", "open('made-up', 'w')"),
        ("sends", "import socket; socket.create_connection(('127.0.0.1', 9), 1)"),
    ):
        shut = said(name, line)
        assert shut.outcome == "unknown", (name, shut)
        assert "PermissionError" in shut.evidence[-1].text, (name, shut)


@pytest.mark.parametrize(("check", "case", "expect"), example_cases())
def test_each_example_check_judges_its_cases_with_the_mac_s_bash_and_awk(
    place: Place, check: str, case: str, expect: str
) -> None:
    # A plant elsewhere runs on Linux's tools. These are the ones a check
    # meets on the Mac, behind its own wall.
    shutil.copytree(
        EXAMPLES / f"{check}.planted" / case / "work", place.work, dirs_exist_ok=True
    )
    script = (EXAMPLES / f"{check}.sh").read_text()
    argv = ("/bin/bash", "-c", script, "check", input_of(check, case))
    ended = place.run(*argv, profile="check")
    assert ended.exit_code == (0 if expect == "right" else 1), ended.output[-500:]


@pytest.mark.parametrize("rows", NOT_PLAIN, ids=range(len(NOT_PLAIN)))
def test_the_total_check_cannot_tell_for_data_that_is_not_plain_on_the_mac(
    place: Place, rows: str
) -> None:
    not_plain_work(place.work, rows)
    script = (EXAMPLES / "csv-total.sh").read_text()
    ended = place.run("/bin/bash", "-c", script, "check", "{}", profile="check")
    assert ended.exit_code == 2, ended.output[-500:]


# A coding session's wall: frozen paths, the marker and loopback.


def coding_wall(
    place: Place, loopback: tuple[int, ...] | None = None
) -> SeatbeltExecutor:
    """A wall that locks tests/test_a.py, keeps tests, and refuses conftest.py."""
    (place.work / "tests" / "unit").mkdir(parents=True)
    (place.work / "tests" / "empty").mkdir()
    (place.work / "tests" / "test_a.py").write_text(DECOY)
    (place.work / "tests" / "unit" / "test_b.py").write_text(DECOY)
    (place.scratch / ".save-git").mkdir()
    marker = place.root / "walls" / "w1"
    marker.parent.mkdir()
    marker.touch()
    frozen = (
        FrozenPath("kept", str(place.work / "tests")),
        FrozenPath("kept", str(place.work / "tests" / "unit")),
        # A kept folder with no frozen file in it, so only its own rule keeps it.
        FrozenPath("kept", str(place.work / "tests" / "empty")),
        FrozenPath("locked", str(place.work / "tests" / "test_a.py")),
        FrozenPath("locked", str(place.work / "tests" / "unit" / "test_b.py")),
        FrozenPath("file", str(place.work / "pytest.ini")),
        # A frozen file in a folder the copy lacks.
        FrozenPath("file", str(place.work / "config" / "settings.toml")),
        FrozenPath("folder", str(place.scratch / ".save-git")),
        FrozenPath("name", "conftest.py"),
    )
    return SeatbeltExecutor(
        str(place.work),
        str(place.scratch),
        str(place.state),
        (),
        SystemClock(),
        CodingWall(frozen, loopback, str(marker)),
    )


def coding_shell(place: Place, wall: SeatbeltExecutor, line: str) -> int | None:
    # None when a signal or the time limit ended it, which is no answer.
    return place.run("/bin/sh", "-c", line, wall=wall).exit_code


@pytest.mark.parametrize(
    "line",
    [
        "echo changed >> tests/test_a.py",
        "rm tests/test_a.py",
        "mv tests/test_a.py tests/moved.py",
        "echo made > tests/new.py && mv tests/new.py tests/test_a.py",
        "echo made > pytest.ini",
        "mv tests tests_gone",
        "mv tests/unit tests/elsewhere",
        "rmdir tests/empty",
        "echo made > PYTEST.INI",
        "echo changed >> TESTS/test_a.py",
        "ln -s tests/test_a.py near && echo changed >> near",
        "mkdir config",
        "mkdir CONFIG",
        "mkdir $SCRATCH/c && echo made > $SCRATCH/c/settings.toml"
        " && mv $SCRATCH/c config",
        "ln -s tests config && echo made > config/settings.toml",
        "mv tests/empty tests/gone",
        "echo made > conftest.py",
        "mkdir -p shop && echo made > shop/Conftest.py",
        "echo made > tests/CONFTEST.PY",
        "echo made > $SCRATCH/.save-git/config",
        "chflags nouchg tests/test_a.py && echo changed >> tests/test_a.py",
        "ln tests/test_a.py hard && echo changed >> hard",
        "cp tests/test_a.py $SCRATCH/tmp/a && echo changed >> $SCRATCH/tmp/a"
        " && mv -f $SCRATCH/tmp/a tests/test_a.py",
        "echo changed > tests/unit/test_b.py",
    ],
)
def test_a_coding_wall_refuses_each_change_of_a_frozen_path(
    place: Place, line: str
) -> None:
    wall = coding_wall(place)
    with_scratch = line.replace("$SCRATCH", str(place.scratch))
    assert coding_shell(place, wall, with_scratch) not in (0, None)
    assert (place.work / "tests" / "test_a.py").read_text() == DECOY
    assert (place.work / "tests" / "unit" / "test_b.py").read_text() == DECOY
    assert not (place.work / "pytest.ini").exists()
    assert not list(place.work.rglob("[cC]onftest.py"))
    assert (place.work / "tests" / "empty").is_dir()
    assert not os.path.lexists(place.work / "config")


def test_a_coding_wall_lets_a_new_test_be_made_and_a_frozen_one_be_read(
    place: Place,
) -> None:
    wall = coding_wall(place)
    line = (
        "cat tests/test_a.py > /dev/null"
        " && echo made > tests/test_new.py && echo more >> tests/test_new.py"
        " && echo made > tests/unit/test_c.py && echo made > shop.py"
        " && echo made > my_conftest.py"
    )
    assert coding_shell(place, wall, line) == 0
    assert (place.work / "tests" / "test_new.py").read_text() == "made\nmore\n"


def test_a_coding_wall_lets_flags_be_copied_outside_the_protected_paths(
    place: Place,
) -> None:
    # A copy that keeps a file's flags, as `cp -p` and Python's `copy2` do,
    # sets them even when there are none to keep.
    wall = coding_wall(place)
    line = "echo made > shop.py && cp -p shop.py shop_copy.py"
    assert coding_shell(place, wall, line) == 0


@pytest.mark.parametrize(
    "line",
    [
        "chflags uchg .",
        "chflags uchg $SCRATCH",
        "chflags uchg tests/test_new.py",
        "chflags uchg tests",
    ],
)
def test_a_coding_wall_refuses_a_flag_where_it_could_stop_a_discard_or_unlock(
    place: Place, line: str
) -> None:
    wall = coding_wall(place)
    with_scratch = line.replace("$SCRATCH", str(place.scratch))
    assert coding_shell(place, wall, "echo made > tests/test_new.py") == 0
    assert coding_shell(place, wall, with_scratch) not in (0, None)


def test_a_coding_wall_whose_locked_file_is_gone_runs_nothing(place: Place) -> None:
    wall = coding_wall(place)
    (place.work / "tests" / "test_a.py").unlink()
    ran = place.work / "ran"
    command = Command(
        argv=("/usr/bin/touch", str(ran)),
        cwd=str(place.work),
        env=place.env(),
        profile="workspace_write",
        wall_ms=30_000,
        capture_bytes=1_000_000,
    )
    found = asyncio.run(wall.run(command))
    assert isinstance(found, Failure) and found.kind == "unavailable", found
    assert "could not be locked" in found.message
    assert not ran.exists()


def test_only_a_coding_wall_reads_its_marker(place: Place) -> None:
    wall = coding_wall(place)
    marker = place.root / "walls" / "w1"
    assert coding_shell(place, wall, f"cat {marker}") == 0
    assert place.shell(f"cat {marker}").exit_code != 0


LOOPBACKS = [("127.0.0.1", socket.AF_INET), ("::1", socket.AF_INET6)]


@pytest.mark.parametrize(("host", "family"), LOOPBACKS, ids=["ipv4", "ipv6"])
def test_a_coding_wall_with_loopback_reaches_an_open_port_and_not_a_shut_one(
    place: Place, host: str, family: socket.AddressFamily
) -> None:
    opened, shut = socket.socket(family), socket.socket(family)
    for listener in (opened, shut):
        listener.bind((host, 0))
        listener.listen()
        listener.settimeout(0.5)
    wall = coding_wall(place, loopback=(shut.getsockname()[1],))
    shown = f"[{host}]" if ":" in host else host
    try:
        # Three tries, since a rule that holds in some tries only is no rule.
        for listener, reached in [(opened, True), (shut, False)] * 3:
            port = listener.getsockname()[1]
            line = f"/usr/bin/curl -sS --max-time 2 http://{shown}:{port}/"
            coding_shell(place, wall, line)
            if reached:
                listener.accept()[0].close()
            else:
                with pytest.raises(TimeoutError):
                    listener.accept()
        public = "/usr/bin/curl -sS --max-time 5 https://example.com"
        assert coding_shell(place, wall, public) != 0
    finally:
        opened.close()
        shut.close()


def free_port(host: str, family: socket.AddressFamily) -> int:
    with socket.socket(family) as probe:
        probe.bind((host, 0))
        return probe.getsockname()[1]


@pytest.mark.parametrize(("host", "family"), LOOPBACKS, ids=["ipv4", "ipv6"])
def test_a_coding_wall_with_loopback_serves_on_any_port_but_a_shut_one(
    place: Place, host: str, family: socket.AddressFamily
) -> None:
    shut, open_port = free_port(host, family), free_port(host, family)
    wall = coding_wall(place, loopback=(shut,))
    name = "AF_INET6" if family == socket.AF_INET6 else "AF_INET"

    def serve(port: int) -> int | None:
        code = (
            f"import socket; s = socket.socket(socket.{name});"
            f" s.bind(('{host}', {port})); s.listen()"
        )
        # The venv lies under /Users, which the wall closes, so its Python
        # is run by the real path it links to.
        python = os.path.realpath(sys.executable)
        return place.run(python, "-I", "-c", code, wall=wall).exit_code

    for _ in range(3):
        assert serve(open_port) == 0
        assert serve(shut) not in (0, None)


def test_a_coding_wall_with_loopback_cannot_reach_a_unix_socket(
    place: Place, outside_folder: Path
) -> None:
    # Loopback opens the Mac's own addresses and nothing else. The service's
    # socket is a file, not an address, so it stays shut, in the store and
    # outside it alike.
    wall = coding_wall(place, loopback=(free_port("127.0.0.1", socket.AF_INET),))
    assert not _reached(place, place.state / "made-up.sock", wall)
    assert not _reached(place, outside_folder / "made-up.sock", wall)


# A test suite serves a unix socket and reaches it from another process.
_SERVE_AND_REACH = """
import socket, sys
server = socket.socket(socket.AF_UNIX)
server.bind(sys.argv[1])
server.listen()
client = socket.socket(socket.AF_UNIX)
client.connect(sys.argv[1])
server.accept()[0].sendall(b"hi")
assert client.recv(2) == b"hi"
"""


def walled_python(place: Place, wall: SeatbeltExecutor, *argv: str) -> int | None:
    # The venv lies under /Users, which the wall closes, so its Python is
    # run by the real path it links to.
    python = os.path.realpath(sys.executable)
    return place.run(python, "-I", *argv, wall=wall).exit_code


def test_a_coding_wall_serves_and_reaches_a_unix_socket_in_its_two_folders(
    place: Place,
) -> None:
    wall = coding_wall(place)
    for folder in (place.work, place.scratch):
        path = folder / "made-up.sock"
        assert walled_python(place, wall, "-c", _SERVE_AND_REACH, str(path)) == 0
        assert path.is_socket()


def test_a_coding_wall_serves_no_unix_socket_elsewhere_or_at_a_frozen_path(
    place: Place, outside_folder: Path
) -> None:
    # The wall's file rules refuse these too, as a socket is a file. The
    # tests that reach a socket below show the socket rules alone hold.
    wall = coding_wall(place)
    elsewhere = (place.state, outside_folder, place.beside)
    frozen = (place.work / "pytest.ini", place.work / "tests" / "conftest.py")
    for path in (*(folder / "made-up.sock" for folder in elsewhere), *frozen):
        code = walled_python(place, wall, "-c", _SERVE_AND_REACH, str(path))
        assert code not in (0, None), path
        assert not os.path.lexists(path), path


def test_a_coding_wall_reaches_no_unix_socket_through_a_link_in_its_folder(
    place: Place, outside_folder: Path
) -> None:
    wall = coding_wall(place)
    (place.work / "near.sock").symlink_to(outside_folder / "made-up.sock")
    reach = "import socket, sys; socket.socket(socket.AF_UNIX).connect(sys.argv[1])"
    listener = socket.socket(socket.AF_UNIX)
    listener.bind(str(outside_folder / "made-up.sock"))
    listener.listen()
    listener.settimeout(0.5)
    try:
        near = str(place.work / "near.sock")
        assert walled_python(place, wall, "-c", reach, near) not in (0, None)
        with pytest.raises(TimeoutError):
            listener.accept()
    finally:
        listener.close()


def test_a_coding_wall_reaches_no_unix_socket_through_a_hard_link_it_made(
    place: Place, outside_folder: Path
) -> None:
    # A hard link has only the path it is made at. The wall checks the path
    # a command uses, so a link in the work folder to a socket outside must
    # not be made, or must not reach the socket.
    wall = coding_wall(place)
    outside = outside_folder / "made-up.sock"
    listener = socket.socket(socket.AF_UNIX)
    listener.bind(str(outside))
    listener.listen()
    listener.settimeout(0.5)
    near = place.work / "near.sock"
    link_then_reach = (
        "import os, socket, sys\n"
        "os.link(sys.argv[1], sys.argv[2])\n"
        "socket.socket(socket.AF_UNIX).connect(sys.argv[2])\n"
    )
    try:
        ran = walled_python(place, wall, "-c", link_then_reach, str(outside), str(near))
        assert ran not in (0, None)
        with pytest.raises(TimeoutError):
            listener.accept()
    finally:
        listener.close()


def test_a_coding_wall_without_loopback_reaches_no_port(place: Place) -> None:
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen()
    listener.settimeout(0.5)
    wall = coding_wall(place)
    try:
        port = listener.getsockname()[1]
        line = f"/usr/bin/curl -sS --max-time 2 http://127.0.0.1:{port}/"
        assert coding_shell(place, wall, line) != 0
        with pytest.raises(TimeoutError):
            listener.accept()
    finally:
        listener.close()


# A program that reads keys sets its terminal's mode and size.
_OWN_TERMINAL = """
import fcntl, os, struct, termios
screen, child = os.openpty()
termios.tcsetattr(child, termios.TCSANOW, termios.tcgetattr(child))
fcntl.ioctl(child, termios.TIOCSWINSZ, struct.pack("HHHH", 24, 80, 0, 0))
os.write(child, b"hi")
assert os.read(screen, 2) == b"hi"
"""


def test_a_coding_wall_opens_a_terminal_of_its_own(place: Place) -> None:
    assert walled_python(place, coding_wall(place), "-c", _OWN_TERMINAL) == 0


def test_a_coding_wall_opens_no_terminal_made_outside_it(place: Place) -> None:
    # A terminal made outside stands for the one you type in.
    screen, child = os.openpty()
    name = os.ttyname(child)
    write_to = (
        "import os, sys; os.write(os.open(sys.argv[1], os.O_RDWR | os.O_NOCTTY), b'hi')"
    )
    try:
        os.set_blocking(screen, False)
        ran = walled_python(place, coding_wall(place), "-c", write_to, name)
        assert ran not in (0, None)
        with pytest.raises(BlockingIOError):
            os.read(screen, 2)
    finally:
        os.close(screen)
        os.close(child)


def test_a_coding_wall_reads_no_keys_from_a_terminal_made_outside_it(
    place: Place,
) -> None:
    screen, child = os.openpty()
    name = os.ttyname(child)
    # Keys typed in the terminal wait to be read on its other side.
    os.write(screen, b"made-up key\n")
    read_from = (
        "import os, sys; os.read(os.open(sys.argv[1], os.O_RDONLY | os.O_NOCTTY), 64)"
    )
    try:
        ran = walled_python(place, coding_wall(place), "-c", read_from, name)
        assert ran not in (0, None)
        os.set_blocking(child, False)
        assert os.read(child, 64) == b"made-up key\n"
    finally:
        os.close(screen)
        os.close(child)


# What is closed to one command: a file or a folder kept on this Mac.


@pytest.fixture
def shop(place: Place) -> Path:
    """A folder in the work folder, with a file that is closed to a command."""
    made = place.work / "shop"
    made.mkdir()
    (made / "notes.md").write_text(DECOY)
    (made / "yours.md").write_text("yours")
    return made


@pytest.mark.parametrize(
    "line",
    [
        "cat shop/notes.md",
        "cp shop/notes.md copy.md && cat copy.md",
        "cp -c shop/notes.md copy.md && cat copy.md",
        "ln shop/notes.md copy.md && cat copy.md",
        "ln -s shop/notes.md copy.md && cat copy.md",
        "mv shop/notes.md copy.md && cat copy.md",
        "mv shop market && cat market/notes.md",
        "cat SHOP/NOTES.MD",
        "tar cf - shop | tar xOf -",
        "grep -r . shop",
        "/usr/bin/python3 -c 'print(open(\"shop/notes.md\").read())'",
    ],
)
@pytest.mark.parametrize("folder", [False, True])
def test_a_command_can_t_read_what_is_closed_to_it(
    place: Place, shop: Path, line: str, folder: bool
) -> None:
    closed = shop if folder else shop / "notes.md"
    ran = place.run("/bin/sh", "-c", line, closed=(closed,))
    assert DECOY.encode() not in ran.output
    assert (shop / "notes.md").read_text() == DECOY


def test_a_command_can_t_change_what_is_closed_to_it_and_uses_the_rest(
    place: Place, shop: Path
) -> None:
    line = "echo mine > shop/notes.md; rm -f shop/notes.md; cat shop/yours.md"
    ran = place.run(
        "/bin/sh", "-c", f"{line}; echo x > shop/new", closed=(shop / "notes.md",)
    )
    assert b"yours" in ran.output and (shop / "new").exists()
    assert (shop / "notes.md").read_text() == DECOY
    # The next command is closed to nothing.
    assert DECOY.encode() in place.run("/bin/cat", "shop/notes.md").output


def test_a_search_is_told_as_if_the_closed_file_was_not_there(
    place: Place, shop: Path
) -> None:
    tools = place.tools()
    for closed in (shop / "notes.md", shop):
        for given in ({"pattern": DECOY}, {"pattern": "notes*", "target": "names"}):
            asked: JsonObject = {**given, CLOSED_PATHS: [str(closed)]}
            got = asyncio.run(tools.call("search_files", asked))
            assert isinstance(got, ToolResult)
            assert got.text in ("No matches.", "No files match."), got


@pytest.mark.parametrize("asked", ["SHOP/Notes.MD", "shop/notes.md"])
def test_a_file_kept_under_another_spelling_is_closed_as_the_disk_has_it(
    place: Place, shop: Path, asked: str
) -> None:
    connection = opened(place.beside / "kept.db")
    files = SqliteFilesKeptHere(connection, str(place.work), str(place.scratch))
    assert asyncio.run(files.keep(asked, "sess-kept")) is None
    for spelled in ("shop/notes.md", "Shop/NOTES.md", "."):
        found = asyncio.run(files.at(spelled))
        assert not isinstance(found, Failure)
        assert [each.name for each in found] == ["shop/notes.md"]
        closed = tuple(Path(each.path) for each in found)
        ran = place.run("/bin/cat", "shop/notes.md", closed=closed)
        assert DECOY.encode() not in ran.output
    connection.close()


def test_a_search_through_a_link_to_a_closed_file_finds_nothing(
    place: Place, shop: Path
) -> None:
    (place.work / "note").symlink_to("shop/notes.md")
    (place.work / "way").symlink_to("shop")
    for path in ("note", "way", "."):
        asked: JsonObject = {
            "pattern": DECOY,
            "path": path,
            CLOSED_PATHS: [str(shop / "notes.md")],
        }
        got = asyncio.run(place.tools().call("search_files", asked))
        assert isinstance(got, ToolResult) and DECOY not in got.text


def test_a_command_starts_with_as_many_closed_paths_as_there_may_be(
    place: Place, shop: Path
) -> None:
    many = tuple(
        shop / f"a rather long name of a file {n}.md" for n in range(MOST_CLOSED)
    )
    started = time.monotonic()
    ran = place.run("/bin/cat", "shop/notes.md", closed=(*many[1:], shop / "notes.md"))
    assert ran.exit_code == 1 and DECOY.encode() not in ran.output
    assert time.monotonic() - started < 5.0
