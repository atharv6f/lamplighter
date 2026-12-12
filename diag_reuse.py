"""Probe only: does a coding wall keep reading a terminal number it held before."""

import os
import subprocess
import sys
import tempfile
import time

from lamplighter.adapters.seatbelt.coding_wall import coding_rules
from lamplighter.adapters.seatbelt import CodingWall
from lamplighter.adapters.seatbelt.profile import coding_profile_text

INSIDE = """
import os, sys, time
names = []
for _ in range(int(sys.argv[2])):
    screen, child = os.openpty()
    names.append(os.ttyname(child))
    os.close(child); os.close(screen)
print(" ".join(sorted(set(names))), flush=True)
while not os.path.exists(sys.argv[1]):
    time.sleep(0.05)
for name in sorted(set(names)):
    try:
        fd = os.open(name, os.O_RDONLY | os.O_NOCTTY)
        os.set_blocking(fd, False)
        try:
            print(name, "REUSED READ:", os.read(fd, 64))
        except BlockingIOError:
            print(name, "REUSED OPEN, nothing waiting")
    except Exception as e:
        print(name, "refused:", e)
"""

home = os.path.realpath(os.path.expanduser("~"))
root = tempfile.mkdtemp(dir=home, prefix="diag-reuse-")
work, scratch, state = (os.path.join(root, n) for n in ("work", "scratch", "state"))
for f in (work, scratch, state):
    os.makedirs(f)
marker = os.path.join(root, "marker")
for path in (marker, marker + ".twin"):
    open(path, "w").close()
rules = coding_rules(CodingWall((), None, marker), (work, scratch))
text = coding_profile_text("workspace_write", 0, rules)
profile = os.path.join(root, "p.sb")
with open(profile, "w") as out:
    out.write(text)
for count in (1, 8):
    go = os.path.join(work, f"go{count}")
    inside = subprocess.Popen(
        ["/usr/bin/sandbox-exec", "-f", profile, f"-DWORK={work}", f"-DSCRATCH={scratch}",
         f"-DSTATE={state}", os.path.realpath(sys.executable), "-I", "-c", INSIDE, go, str(count)],
        cwd=work, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    held = set(inside.stdout.readline().split())
    print(f"== {count} opened and closed inside: {sorted(held)}")
    taken, mine = [], []
    for _ in range(300):
        screen, child = os.openpty()
        name = os.ttyname(child)
        if name in held:
            os.write(screen, b"made-up key\n")
            mine.append((name, screen, child))
        else:
            taken.append((screen, child))
        if {m[0] for m in mine} == held:
            break
    print("outside got back:", sorted(m[0] for m in mine))
    open(go, "w").close()
    out, err = inside.communicate(timeout=30)
    print(out.strip(), err.strip()[-600:])
    for name, screen, child in mine:
        os.set_blocking(child, False)
        try:
            print("  ", name, "keys still there:", os.read(child, 64))
        except BlockingIOError:
            print("  ", name, "keys GONE")
        os.close(screen); os.close(child)
    for screen, child in taken:
        os.close(screen); os.close(child)
