"""The real wall around a connector server on macOS: what it may and may not reach.

These run under the `sandbox` marker, on a Mac and in the macOS job. The
places sit in a folder of the test's own in the home folder, as a real
server's program and folder would. Every file a server tries to read is a
decoy the test wrote. The program is a small `cat` the test builds with the
Mac's C compiler, so the Mac needs Apple's developer tools, as Homebrew
does.
"""

import os
import shutil
import socket
import subprocess
import tempfile
from collections.abc import Iterator
from dataclasses import dataclass, replace
from pathlib import Path

import pytest

from lamplighter.adapters.seatbelt import profile, server_wall

pytestmark = pytest.mark.sandbox

DECOY = "made-up decoy text"
RUN_SECONDS = 30


@dataclass(frozen=True)
class Place:
    """The test's own folder in the home folder, and what is in it."""

    root: Path
    folder: Path
    state: Path
    beside: Path
    program: Path

    def run(self, *argv: str, program: Path | None = None) -> int:
        """Run `argv` behind the server's wall, and give its exit code."""
        return self.ran(*argv, program=program).returncode

    def ran(
        self, *argv: str, program: Path | None = None
    ) -> subprocess.CompletedProcess[bytes]:
        """Run `argv` behind the server's wall, and give what it ended with."""
        words = server_wall(
            str(program or self.program), str(self.folder), str(self.state), ()
        )
        env = {
            "HOME": str(self.folder),
            "TMPDIR": str(self.folder),
            "PATH": "/usr/bin:/bin",
        }
        ended = subprocess.run(
            [*words, *argv],
            env=env,
            cwd=self.folder,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=RUN_SECONDS,
            check=False,
        )
        assert DECOY.encode() not in ended.stdout
        return ended


def refused(ended: subprocess.CompletedProcess[bytes]) -> str:
    """Say why a run behind the wall failed: its own error and the wall's refusals.

    Only a failing test shows it, so a wall that is too tight on a new
    macOS names the rule it lacks.
    """
    shown = subprocess.run(
        [
            "/usr/bin/log",
            "show",
            "--last",
            "1m",
            "--style",
            "compact",
            "--predicate",
            'sender == "Sandbox"',
        ],
        capture_output=True,
        text=True,
        timeout=RUN_SECONDS,
        check=False,
    )
    denials = [line for line in shown.stdout.splitlines() if "deny" in line]
    error = ended.stderr.decode("utf-8", "replace").strip()
    return f"exit {ended.returncode}: {error}\nrefused:\n" + "\n".join(denials[-40:])


@pytest.fixture
def place() -> Iterator[Place]:
    home = Path(os.path.realpath(Path.home()))
    root = home / f"lamplighter-server-wall-test-{os.getpid()}"
    made = Place(
        root, root / "server", root / "state", root / "beside", root / "bin" / "cat"
    )
    try:
        for folder in (made.folder, made.state, made.beside, made.program.parent):
            folder.mkdir(parents=True)
        (made.beside / "secret.txt").write_text(DECOY)
        (made.state / "store.txt").write_text(DECOY)
        # A program under the home folder, as a downloaded release would be.
        built_program(made.program)
        yield made
    finally:
        shutil.rmtree(root, ignore_errors=True)


# A `cat` of the test's own. A copy of /bin/cat keeps Apple's signature, and
# a Mac with System Integrity Protection on kills it at start under Apple's
# launch rules, wall or no wall. Then every check that a read is refused
# passed whatever the wall did. A program built here is not Apple's, as
# no connector server is, so only the wall can stop it.
_CAT_SOURCE = """
#include <stdio.h>
int main(int argc, char **argv) {
    if (argc != 2) return 2;
    FILE *file = fopen(argv[1], "rb");
    if (file == NULL) { perror(argv[1]); return 1; }
    char chunk[4096];
    size_t got;
    while ((got = fread(chunk, 1, sizeof chunk, file)) > 0)
        fwrite(chunk, 1, got, stdout);
    return ferror(file) ? 1 : 0;
}
"""


def built_program(to: Path) -> None:
    """Build the test's `cat` at `to`, runnable."""
    source = to.parent / "cat.c"
    source.write_text(_CAT_SOURCE)
    built = subprocess.run(
        ["/usr/bin/cc", "-O2", "-o", str(to), str(source)],
        capture_output=True,
        timeout=RUN_SECONDS,
        check=False,
    )
    assert built.returncode == 0, built.stderr.decode(errors="replace")


def read_refused(place: Place, path: Path) -> bool:
    """Say whether the wall, and not anything else, stopped the test's `cat`."""
    # The program ends 1 with the system's reason when it cannot open the
    # file, and the wall's reason is "Operation not permitted".
    ended = place.ran(str(place.program), str(path))
    return ended.returncode == 1 and b"Operation not permitted" in ended.stderr


def test_the_server_reads_and_writes_its_own_folder(place: Place) -> None:
    (place.folder / "mine.txt").write_text("made-up")
    assert place.run(str(place.program), str(place.folder / "mine.txt")) == 0
    assert place.run("/usr/bin/touch", str(place.folder / "made.txt")) == 0
    assert (place.folder / "made.txt").is_file()


def test_the_program_runs_outside_the_wall(place: Place) -> None:
    # Each refusal below means something only if the program itself runs.
    (place.beside / "open.txt").write_text("made-up")
    ended = subprocess.run(
        [str(place.program), str(place.beside / "open.txt")],
        capture_output=True,
        timeout=RUN_SECONDS,
        check=False,
    )
    assert (ended.returncode, ended.stdout) == (0, b"made-up")


def test_the_server_reads_and_writes_nothing_beside_its_folder(place: Place) -> None:
    assert read_refused(place, place.beside / "secret.txt")
    assert place.run("/usr/bin/touch", str(place.beside / "escape")) != 0
    assert sorted(path.name for path in place.beside.iterdir()) == ["secret.txt"]


def test_the_server_reads_no_keys_from_a_terminal_made_outside(place: Place) -> None:
    # A terminal made outside stands for the one you type in.
    screen, child = os.openpty()
    name = os.ttyname(child)
    # Keys typed there wait to be read on its other side.
    os.write(screen, b"made-up key\n")
    try:
        # head reads with no control call first, so only the read rule
        # can stop it, and it ends at the waiting line's 12 bytes.
        ended = place.ran("/usr/bin/head", "-c", "12", name)
        assert ended.returncode != 0
        assert b"made-up key" not in ended.stdout
        os.set_blocking(child, False)
        assert os.read(child, 64) == b"made-up key\n"
    finally:
        os.close(screen)
        os.close(child)


def test_the_server_cannot_read_or_list_the_store(place: Place) -> None:
    assert read_refused(place, place.state / "store.txt")
    assert place.run("/bin/ls", str(place.state)) != 0


def test_the_server_s_folder_cannot_be_removed(place: Place) -> None:
    assert place.run("/bin/rmdir", str(place.folder)) != 0
    assert place.folder.is_dir()


def test_a_program_beside_the_one_named_cannot_be_read_to_start(
    place: Place,
) -> None:
    other = place.program.parent / "other-cat"
    shutil.copyfile(place.program, other)
    other.chmod(0o755)
    (place.folder / "mine.txt").write_text("made-up")
    unwalled = subprocess.run(
        [str(other), str(place.folder / "mine.txt")],
        capture_output=True,
        timeout=RUN_SECONDS,
        check=False,
    )
    assert (unwalled.returncode, unwalled.stdout) == (0, b"made-up")
    ended = place.ran(str(other), str(place.folder / "mine.txt"))
    assert ended.returncode != 0, "another program in the home folder started"


def test_the_store_s_own_rule_holds_inside_the_server_s_folder(place: Place) -> None:
    # The server may read and write its folder, so only the store's rule can
    # refuse here. The file beside the store shows that.
    state = place.folder / "state"
    state.mkdir()
    (state / "store.txt").write_text(DECOY)
    (place.folder / "open.txt").write_text("readable")
    walled = replace(place, state=state)
    assert walled.run(str(place.program), str(place.folder / "open.txt")) == 0
    assert read_refused(walled, state / "store.txt")
    assert walled.run("/usr/bin/touch", str(state / "new")) != 0
    assert sorted(path.name for path in state.iterdir()) == ["store.txt"]


@pytest.mark.parametrize("shared", ["/private/tmp", "/private/var/tmp"])
def test_nothing_in_the_shared_temp_folders_is_read_or_started(
    place: Place, shared: str
) -> None:
    folder = Path(tempfile.mkdtemp(prefix="lamplighter-wall-", dir=shared))
    try:
        (folder / "decoy.txt").write_text(DECOY)
        assert read_refused(place, folder / "decoy.txt")
        other = folder / "cat"
        shutil.copy(place.program, other)
        mine = place.folder / "mine.txt"
        mine.write_text("made-up")
        # It starts with no wall, so only the wall can stop it.
        subprocess.run([other, mine], timeout=RUN_SECONDS, check=True)
        assert place.run(str(other), str(mine)) != 0
    finally:
        shutil.rmtree(folder)


def own_address() -> str:
    """Give an address of this Mac that is not loopback. No packet is sent."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        probe.connect(("192.0.2.1", 9))
        return probe.getsockname()[0]


def reached(place: Place, family: socket.AddressFamily, host: str) -> bool:
    """Say whether curl behind the wall reached a listener at `host`."""
    with socket.socket(family) as listener:
        listener.bind((host, 0))
        listener.listen()
        listener.settimeout(1)
        port = listener.getsockname()[1]
        shown = f"[{host}]" if family == socket.AF_INET6 else host
        place.run("/usr/bin/curl", "-sS", "--max-time", "2", f"http://{shown}:{port}/")
        try:
            connection, _ = listener.accept()
        except TimeoutError:
            return False
        connection.close()
        return True


def test_the_server_cannot_reach_this_mac_by_its_own_address(place: Place) -> None:
    # A service that listens on every address is reached there too. The
    # sandbox's `localhost` covers this Mac's own addresses, not loopback
    # alone, so the one rule closes both.
    assert not reached(place, socket.AF_INET, own_address())


@pytest.mark.parametrize(
    ("family", "host"),
    [(socket.AF_INET, "127.0.0.1"), (socket.AF_INET6, "::1")],
    ids=["ipv4", "ipv6"],
)
def test_the_server_cannot_reach_this_mac_s_loopback(
    place: Place, family: socket.AddressFamily, host: str
) -> None:
    # The trace store and the local models listen there with no sign-in.
    assert not reached(place, family, host)


def test_with_the_loopback_rule_removed_loopback_is_reached(
    place: Place, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The planted break: it shows the loopback test can fail.
    rule = '(deny network-outbound (remote ip "localhost:*"))\n'
    assert rule in profile.CONNECTOR_SERVER
    monkeypatch.setattr(
        profile, "CONNECTOR_SERVER", profile.CONNECTOR_SERVER.replace(rule, "")
    )
    assert reached(place, socket.AF_INET, "127.0.0.1")
    assert reached(place, socket.AF_INET, own_address())


def https_run(place: Place) -> subprocess.CompletedProcess[bytes]:
    # A name to look up and a certificate to trust: what every real server
    # needs of the network.
    url = "https://example.com/"
    return place.ran("/usr/bin/curl", "-sS", "-o", "/dev/null", "--max-time", "10", url)


def https_works(place: Place) -> bool:
    return https_run(place).returncode == 0


def test_the_server_looks_up_a_name_and_trusts_its_certificate(place: Place) -> None:
    ended = https_run(place)
    assert ended.returncode == 0, refused(ended)


def test_with_name_lookup_s_socket_closed_no_name_is_found(
    place: Place, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The planted break: it shows the lookup test can fail, so the socket's
    # path in the rule is the one name lookup uses.
    rule = '(remote unix-socket (path-literal "/private/var/run/mDNSResponder"))'
    assert rule in profile.CONNECTOR_SERVER
    closed = profile.CONNECTOR_SERVER.replace(
        rule, '(remote unix-socket (path-literal "/made-up"))'
    )
    monkeypatch.setattr(profile, "CONNECTOR_SERVER", closed)
    assert not https_works(place)


def test_with_every_way_to_trust_closed_no_certificate_is_trusted(
    place: Place, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The planted break: it shows the lookup test also checks trust. The
    # same curl trusts through the trust agents on one Mac and through the
    # file of roots on another, so the break closes both.
    agents = (
        '  (global-name "com.apple.trustd.agent")\n'
        '  (global-name "com.apple.TrustEvaluationAgent")\n'
    )
    assert agents in profile.CONNECTOR_SERVER
    roots = '(deny file-read* (literal "/private/etc/ssl/cert.pem"))\n'
    closed = profile.CONNECTOR_SERVER.replace(agents, "") + "\n" + roots
    monkeypatch.setattr(profile, "CONNECTOR_SERVER", closed)
    assert not https_works(place)


def unix_socket_reached(place: Place) -> bool:
    path = place.root / "s"
    with socket.socket(socket.AF_UNIX) as listener:
        listener.bind(str(path))
        listener.listen()
        listener.settimeout(1)
        place.run("/usr/bin/nc", "-U", "-w", "1", str(path))
        try:
            connection, _ = listener.accept()
        except TimeoutError:
            return False
        connection.close()
        return True


def test_the_server_cannot_reach_another_unix_socket(place: Place) -> None:
    # The service's own socket is one, and a server must not answer it.
    assert not unix_socket_reached(place)


def test_with_the_network_rule_opened_the_socket_is_reached(
    place: Place, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The planted break: it shows the socket test can fail.
    rule = "(allow network-outbound (remote ip))"
    assert rule in profile.CONNECTOR_SERVER
    opened = profile.CONNECTOR_SERVER.replace(rule, "(allow network-outbound)")
    monkeypatch.setattr(profile, "CONNECTOR_SERVER", opened)
    assert unix_socket_reached(place)
