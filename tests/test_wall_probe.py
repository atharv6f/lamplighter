"""A probe of the macOS sandbox's rule order, printed for reading. Not for merging."""

import os
import shutil
import socket
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.sandbox

BASE = "(version 1)\n(allow default)\n"


def sandboxed(profile: str, line: str, cwd: str) -> int:
    done = subprocess.run(
        ["/usr/bin/sandbox-exec", "-p", profile, "--", "/bin/sh", "-c", line],
        cwd=cwd,
        capture_output=True,
        timeout=20,
    )
    return done.returncode


def reached(profile: str, cwd: str, host: str = "127.0.0.1", family: int = socket.AF_INET) -> dict[str, bool]:
    results: dict[str, bool] = {}
    listener = socket.socket(family)
    listener.bind((host, 0))
    listener.listen()
    listener.settimeout(1.0)
    port = listener.getsockname()[1]
    text = profile.replace("PORT", str(port))
    shown = f"[{host}]" if ":" in host else host
    sandboxed(text, f"/usr/bin/curl -sS --max-time 2 http://{shown}:{port}/ >/dev/null 2>&1", cwd)
    try:
        listener.accept()[0].close()
        results["reached"] = True
    except TimeoutError:
        results["reached"] = False
    listener.close()
    return results


NETWORK = {
    "allow_all_then_deny_port_ip": '(deny network*)\n(allow network-outbound (remote ip "localhost:*"))\n(deny network-outbound (remote ip "localhost:PORT"))',
    "allow_all_then_deny_port_tcp": '(deny network*)\n(allow network-outbound (remote ip "localhost:*"))\n(deny network-outbound (remote tcp "localhost:PORT"))',
    "allow_require_not": '(deny network*)\n(allow network-outbound (require-all (remote ip "localhost:*") (require-not (remote ip "localhost:PORT"))))',
    "allow_require_not_tcp": '(deny network*)\n(allow network-outbound (require-all (remote ip "localhost:*") (require-not (remote tcp "localhost:PORT"))))',
    "deny_star_port": '(deny network*)\n(allow network-outbound (remote ip "localhost:*"))\n(deny network-outbound (remote ip "*:PORT"))',
    "only_allow_port": '(deny network*)\n(allow network-outbound (remote ip "localhost:PORT"))',
    "only_allow_other_port": '(deny network*)\n(allow network-outbound (remote ip "localhost:1"))',
    "deny_all_outbound": '(deny network*)',
    "allow_star": '(deny network*)\n(allow network-outbound (remote ip "localhost:*"))',
}


def test_probe(tmp_path: Path) -> None:
    home = Path.home() / f"lamplighter-probe-{os.getpid()}"
    shutil.rmtree(home, ignore_errors=True)
    home.mkdir()
    try:
        lines: list[str] = []
        for name, rules in NETWORK.items():
            for host, family in (("127.0.0.1", socket.AF_INET), ("::1", socket.AF_INET6)):
                got = reached(BASE + rules, str(home), host, family)
                lines.append(f"NET {name} {host} reached={got['reached']}")
        work = os.path.realpath(home)
        # Bind deny on a given port.
        free = socket.socket()
        free.bind(("127.0.0.1", 0))
        bport = free.getsockname()[1]
        free.close()
        bind_line = f"/usr/bin/python3 -c \"import socket; s=socket.socket(); s.bind(('127.0.0.1', {bport})); s.listen()\""
        for name, rules in {
            "bind_allow_then_deny": f'(allow network-bind (local ip "localhost:*"))\n(deny network-bind (local ip "localhost:{bport}"))',
            "bind_require_not": f'(deny network-bind)\n(allow network-bind (require-all (local ip "localhost:*") (require-not (local ip "localhost:{bport}"))))',
            "bind_none": "(deny network-bind)",
            "bind_any": "",
        }.items():
            lines.append(f"BIND {name} exit={sandboxed(BASE + rules, bind_line, work)}")
        # Files: a literal deny on a missing file, written in another case.
        files = {
            "literal_missing_other_case": (f'(deny file-write* (literal "{work}/pytest.ini"))', "echo x > PYTEST.INI", "pytest.ini"),
            "literal_missing_same_case": (f'(deny file-write* (literal "{work}/pytest.ini"))', "echo x > pytest.ini", "pytest.ini"),
            "literal_existing_other_case": (f'(deny file-write* (literal "{work}/keep.txt"))', "echo x >> KEEP.TXT", None),
            "link_to_frozen": (f'(deny file-write* (literal "{work}/keep.txt"))', "ln -s keep.txt l && echo x >> l", None),
            "create_parent_denied": (f'(deny file-write-create (literal "{work}/config"))', "mkdir config", "config"),
            "create_parent_other_case": (f'(deny file-write-create (literal "{work}/config"))', "mkdir CONFIG", "config"),
            "move_folder_in": (f'(deny file-write-create (literal "{work}/config"))', "mkdir x && mv x config", "config"),
            "link_parent_in": (f'(deny file-write-create (literal "{work}/config"))', "ln -s keepdir config", "config"),
            "child_of_create_denied_dir": (f'(deny file-write-create (literal "{work}/keepdir"))', "echo x > keepdir/new.txt", "keepdir/new.txt"),
            "child_of_writestar_denied_dir": (f'(deny file-write* (literal "{work}/keepdir"))', "echo x > keepdir/new2.txt", "keepdir/new2.txt"),
            "rmdir_kept_empty": (f'(deny file-write-unlink (literal "{work}/emptydir"))', "rmdir emptydir", "emptydir"),
            "regex_case_missing": (f'(deny file-write* (regex #"^{work}/[pP][yY][tT][eE][sS][tT]\\\\.[iI][nN][iI]$"))', "echo x > PYTEST.INI", "pytest.ini"),
            "move_folder_with_name": ('(deny file-write* (regex #"^' + work + '(/.*)?/[cC][oO][nN][fF][tT][eE][sS][tT]\\\\.[pP][yY]$"))', f"mkdir -p {tmp_path}/pk 2>/dev/null; mkdir pk2 && mv pk2 pk3 && mkdir -p ../sidepk && echo y > ../sidepk/conftest.py && mv ../sidepk pkg", "pkg/conftest.py"),
        }
        for name, (rule, line, made) in files.items():
            for path in list(home.iterdir()):
                if path.is_dir() and not path.is_symlink():
                    shutil.rmtree(path)
                else:
                    path.unlink()
            (home / "keep.txt").write_text("k\n")
            (home / "keepdir").mkdir()
            (home / "emptydir").mkdir()
            code = sandboxed(BASE + rule, line, work)
            exists = None if made is None else os.path.lexists(home / made)
            content = (home / "keep.txt").read_text()
            lines.append(f"FILE {name} exit={code} made={exists} keep={content!r}")
        shutil.rmtree(Path(work).parent / "sidepk", ignore_errors=True)
        print("\n".join(lines))
        raise AssertionError("PROBE\n" + "\n".join(lines))
    finally:
        shutil.rmtree(home, ignore_errors=True)
