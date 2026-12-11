"""Probe, never merged: which seatbelt rule lets a walled command bind, listen on
and connect to a unix socket inside its own folders, and still not one outside."""

import os
import subprocess
import sys
import tempfile

from lamplighter.adapters.seatbelt.profile import coding_profile_text

CHILD = r"""
import os, socket, sys
path = sys.argv[1]
try:
    s = socket.socket(socket.AF_UNIX); s.bind(path); s.listen()
    c = socket.socket(socket.AF_UNIX); c.connect(path)
    a, _ = s.accept(); c.sendall(b"hi"); assert a.recv(2) == b"hi"
    print("OK bind+listen+connect")
except OSError as e:
    print(f"REFUSED {type(e).__name__} errno={e.errno} {e.strerror}")
"""

CONNECT_ONLY = r"""
import socket, sys
try:
    c = socket.socket(socket.AF_UNIX); c.connect(sys.argv[1]); print("OK connect")
except OSError as e:
    print(f"REFUSED {type(e).__name__} errno={e.errno} {e.strerror}")
"""


def rule(kind: str) -> str:
    w, s = '(param "WORK")', '(param "SCRATCH")'
    match kind:
        case "none":
            return ""
        case "subpath":
            return (
                f"(allow network-bind network-inbound (local unix-socket (subpath {w}) (subpath {s})))\n"
                f"(allow network-outbound (remote unix-socket (subpath {w}) (subpath {s})))"
            )
        case "path-prefix":
            return (
                f"(allow network-bind network-inbound (local unix-socket (path-prefix {w}) (path-prefix {s})))\n"
                f"(allow network-outbound (remote unix-socket (path-prefix {w}) (path-prefix {s})))"
            )
        case "one-rule-each":
            return "\n".join(
                f"(allow network-bind (local unix-socket (subpath {f})))\n"
                f"(allow network-outbound (remote unix-socket (subpath {f})))"
                for f in (w, s)
            )
        case "bind-outbound-only":
            return (
                f"(allow network-bind (local unix-socket (subpath {w}) (subpath {s})))\n"
                f"(allow network-outbound (remote unix-socket (subpath {w}) (subpath {s})))"
            )
    raise ValueError(kind)


def run(text: str, root: str, code: str, path: str) -> str:
    argv = [
        "/usr/bin/sandbox-exec", "-p", text,
        f"-DWORK={root}/work", f"-DSCRATCH={root}/scratch", f"-DSTATE={root}/state",
        "--", os.path.realpath(sys.executable), "-I", "-c", code, path,
    ]
    done = subprocess.run(argv, capture_output=True, text=True, cwd=f"{root}/work")
    return (done.stdout + done.stderr).strip().splitlines()[-1:] .__str__()


def main() -> None:
    for kind in ("none", "subpath", "one-rule-each"):
        root = os.path.realpath(tempfile.mkdtemp(prefix="u", dir="/tmp"))
        for name in ("work", "scratch", "state"):
            os.mkdir(f"{root}/{name}")
        outside = os.path.realpath(tempfile.mkdtemp(prefix="o", dir="/tmp"))
        # A listener outside the wall, made by this unwalled process.
        import socket
        out_path = f"{outside}/o.sock"
        listener = socket.socket(socket.AF_UNIX); listener.bind(out_path); listener.listen()
        text = coding_profile_text("workspace_write", 0, rule(kind))
        print(f"== {kind}")
        print("  in work:    ", run(text, root, CHILD, f"{root}/work/w.sock"))
        print("  in scratch: ", run(text, root, CHILD, f"{root}/scratch/s.sock"))
        print("  in state:   ", run(text, root, CHILD, f"{root}/state/x.sock"))
        print("  outside bind:", run(text, root, CHILD, f"{outside}/b.sock"))
        print("  outside conn:", run(text, root, CONNECT_ONLY, out_path))
        os.symlink(out_path, f"{root}/work/link.sock")
        print("  link->out:  ", run(text, root, CONNECT_ONLY, f"{root}/work/link.sock"))
        listener.close()


main()
