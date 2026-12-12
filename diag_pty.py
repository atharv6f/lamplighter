"""Probe only: which terminal rules let a walled Python open its own pty."""

import os
import subprocess
import sys
import tempfile

from lamplighter.adapters.seatbelt.profile import profile_text

TTY = '#"^/dev/ttys[0-9]+$"'
EXT = '(extension "com.apple.sandbox.pty")'
COMMON = [
    "(allow pseudo-tty)",
    '(allow file-read* file-write* file-ioctl (literal "/dev/ptmx"))',
]
VARIANTS = {
    "no deny": [*COMMON, f"(allow file-read* file-write* file-ioctl (require-all (regex {TTY}) {EXT}))"],
    "deny then ext allow": [*COMMON, f"(deny file-read-data (regex {TTY}))", f"(allow file-read* file-write* file-ioctl (require-all (regex {TTY}) {EXT}))"],
    "deny without ext": [*COMMON, f"(deny file-read-data (require-all (regex {TTY}) (require-not {EXT})))", f"(allow file-read* file-write* file-ioctl (require-all (regex {TTY}) {EXT}))"],
    "ext allow then deny": [*COMMON, f"(allow file-read* file-write* file-ioctl (require-all (regex {TTY}) {EXT}))", f"(deny file-read-data (regex {TTY}))"],
    "deny file-read* then ext allow": [*COMMON, f"(deny file-read* (regex {TTY}))", f"(allow file-read* file-write* file-ioctl (require-all (regex {TTY}) {EXT}))"],
}
OWN = """
import fcntl, os, struct, termios, traceback
try:
    screen, child = os.openpty()
    print("opened", os.ttyname(child))
    termios.tcsetattr(child, termios.TCSANOW, termios.tcgetattr(child))
    fcntl.ioctl(child, termios.TIOCSWINSZ, struct.pack("HHHH", 24, 80, 0, 0))
    os.write(child, b"hi")
    assert os.read(screen, 2) == b"hi"
    print("OWN OK")
except Exception:
    traceback.print_exc()
"""
OUTSIDE = """
import os, sys
try:
    fd = os.open(sys.argv[1], os.O_RDONLY | os.O_NOCTTY)
    print("OUTSIDE READ OPEN:", os.read(fd, 64))
except Exception as e:
    print("outside refused:", e)
"""
home = os.path.realpath(os.path.expanduser("~"))
root = tempfile.mkdtemp(dir=home, prefix="diag-pty-")
work, scratch, state = (os.path.join(root, n) for n in ("work", "scratch", "state"))
for f in (work, scratch, state):
    os.makedirs(f)
base = profile_text("workspace_write", 0)
screen, child = os.openpty()
name = os.ttyname(child)
for label, rules in VARIANTS.items():
    os.write(screen, b"made-up key\n")
    path = os.path.join(root, "p.sb")
    with open(path, "w") as out:
        out.write(base + "\n" + "\n".join(rules) + "\n")
    for code, args in ((OWN, []), (OUTSIDE, [name])):
        ran = subprocess.run(
            ["/usr/bin/sandbox-exec", "-f", path, f"-DWORK={work}", f"-DSCRATCH={scratch}", f"-DSTATE={state}", os.path.realpath(sys.executable), "-I", "-c", code, *args],
            cwd=work, capture_output=True, text=True, timeout=30,
        )
        print(f"== {label} | {'own' if code is OWN else 'outside'} | exit {ran.returncode}")
        print(ran.stdout.strip()[-600:], ran.stderr.strip()[-600:])
    os.set_blocking(child, False)
    try:
        print("   keys still there:", os.read(child, 64))
    except BlockingIOError:
        print("   keys GONE")
