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
    "star_then_deny_ip_star_port": '(deny network*)\n(allow network-outbound (remote ip "localhost:*"))\n(deny network-outbound (remote ip "*:PORT"))',
    "star_then_deny_ip6_star_port": '(deny network*)\n(allow network-outbound (remote ip "localhost:*"))\n(deny network-outbound (remote ip6 "*:PORT"))',
    "star_then_deny_ip4_and_ip6": '(deny network*)\n(allow network-outbound (remote ip "localhost:*"))\n(deny network-outbound (remote ip4 "*:PORT") (remote ip6 "*:PORT"))',
    "star_then_deny_ip_and_ip6": '(deny network*)\n(allow network-outbound (remote ip "localhost:*"))\n(deny network-outbound (remote ip "*:PORT") (remote ip6 "*:PORT"))',
    "star_then_deny_tcp6_star": '(deny network*)\n(allow network-outbound (remote ip "localhost:*"))\n(deny network-outbound (remote tcp6 "*:PORT"))',
    "star_then_deny_ip6_localhost": '(deny network*)\n(allow network-outbound (remote ip "localhost:*"))\n(deny network-outbound (remote ip6 "localhost:PORT"))',
    "star_then_deny_ip4_localhost": '(deny network*)\n(allow network-outbound (remote ip "localhost:*"))\n(deny network-outbound (remote ip4 "localhost:PORT"))',
    "allow_ip4_localhost_only": '(deny network*)\n(allow network-outbound (remote ip4 "localhost:*"))',
    "allow_ip4_then_deny_star": '(deny network*)\n(allow network-outbound (remote ip4 "localhost:*"))\n(deny network-outbound (remote ip "*:PORT"))',
    "deny_first_then_allow": '(deny network*)\n(deny network-outbound (remote ip "localhost:PORT"))\n(allow network-outbound (remote ip "localhost:*"))',
    "allow_star_deny_default_base": '(deny network*)\n(allow network-outbound (remote ip "localhost:*"))\n(deny network-outbound (remote ip "localhost:PORT"))\n(deny network-outbound (remote ip "*:PORT"))',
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
        for v6 in (False, True):
            free = socket.socket(socket.AF_INET6 if v6 else socket.AF_INET)
            host = "::1" if v6 else "127.0.0.1"
            free.bind((host, 0))
            bport = free.getsockname()[1]
            free.close()
            fam = "socket.AF_INET6" if v6 else "socket.AF_INET"
            bind_line = f"/usr/bin/python3 -c \"import socket; s=socket.socket({fam}); s.bind(('{host}', {bport})); s.listen()\""
            for name, rules in {
                "bind_allow_then_deny_localhost": f'(deny network-bind)\n(allow network-bind (local ip "localhost:*"))\n(deny network-bind (local ip "localhost:{bport}"))',
                "bind_allow_then_deny_star": f'(deny network-bind)\n(allow network-bind (local ip "localhost:*"))\n(deny network-bind (local ip "*:{bport}"))',
                "bind_allow_then_deny_ip6_star": f'(deny network-bind)\n(allow network-bind (local ip "localhost:*"))\n(deny network-bind (local ip6 "*:{bport}"))',
                "bind_allow_localhost": '(deny network-bind)\n(allow network-bind (local ip "localhost:*"))',
            }.items():
                lines.append(f"BIND {name} {host} exit={sandboxed(BASE + rules, bind_line, work)}")
        shutil.rmtree(Path(work).parent / "sidepk", ignore_errors=True)
        print("\n".join(lines))
        raise AssertionError("PROBE\n" + "\n".join(lines))
    finally:
        shutil.rmtree(home, ignore_errors=True)
