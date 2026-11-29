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
    "A_ip_allow_ip4_ip6_star_deny": '(deny network*)\n(allow network-outbound (remote ip "localhost:*"))\n(deny network-outbound (remote ip4 "*:PORT") (remote ip6 "*:PORT"))',
    "B_ip4_ip6_allow_ip4_ip6_star_deny": '(deny network*)\n(allow network-outbound (remote ip4 "localhost:*") (remote ip6 "localhost:*"))\n(deny network-outbound (remote ip4 "*:PORT") (remote ip6 "*:PORT"))',
    "C_ip_allow_ip4_ip6_localhost_deny": '(deny network*)\n(allow network-outbound (remote ip "localhost:*"))\n(deny network-outbound (remote ip4 "localhost:PORT") (remote ip6 "localhost:PORT"))',
    "D_ip_allow_ip_star_deny": '(deny network*)\n(allow network-outbound (remote ip "localhost:*"))\n(deny network-outbound (remote ip "*:PORT"))',
    "E_ip_allow_only": '(deny network*)\n(allow network-outbound (remote ip "localhost:*"))',
}


def test_probe(tmp_path: Path) -> None:
    home = Path.home() / f"lamplighter-probe-{os.getpid()}"
    shutil.rmtree(home, ignore_errors=True)
    home.mkdir()
    try:
        lines: list[str] = []
        for name, rules in NETWORK.items():
            for host, family in (("127.0.0.1", socket.AF_INET), ("::1", socket.AF_INET6)):
                for base_name, base in (("allow", BASE), ("deny", "(version 1)\n(deny default)\n(allow process-exec)\n(allow process-fork)\n(allow file-read*)\n(allow file-write-data (literal \"/dev/null\"))\n(allow sysctl-read)\n(allow mach-lookup)\n")):
                    got = [reached(base + rules, str(home), host, family)["reached"] for _ in range(4)]
                    lines.append(f"NET {name} {base_name} {host} reached={got}")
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
                "bind_ip_localhost_deny": f'(deny network-bind)\n(allow network-bind (local ip "localhost:*"))\n(deny network-bind (local ip "localhost:{bport}"))',
                "bind_ip4_ip6_localhost_deny": f'(deny network-bind)\n(allow network-bind (local ip "localhost:*"))\n(deny network-bind (local ip4 "localhost:{bport}") (local ip6 "localhost:{bport}"))',
                "bind_ip4_ip6_star_deny": f'(deny network-bind)\n(allow network-bind (local ip "localhost:*"))\n(deny network-bind (local ip4 "*:{bport}") (local ip6 "*:{bport}"))',
                "bind_allow_localhost": '(deny network-bind)\n(allow network-bind (local ip "localhost:*"))',
            }.items():
                codes = [sandboxed(BASE + rules, bind_line, work) for _ in range(3)]
                lines.append(f"BIND {name} {host} exit={codes}")
        shutil.rmtree(Path(work).parent / "sidepk", ignore_errors=True)
        print("\n".join(lines))
        raise AssertionError("PROBE\n" + "\n".join(lines))
    finally:
        shutil.rmtree(home, ignore_errors=True)
