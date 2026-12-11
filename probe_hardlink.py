"""Probe, never merged: can a walled command hard-link an outside socket into its work folder, and reach it?"""
import os, socket, subprocess, sys, tempfile
from lamplighter.adapters.seatbelt.coding_wall import CodingWall, coding_rules
from lamplighter.adapters.seatbelt.profile import coding_profile_text

home = os.path.realpath(os.path.expanduser("~"))
root = tempfile.mkdtemp(prefix="hl", dir=home)
for n in ("work", "scratch", "state"):
    os.mkdir(f"{root}/{n}")
outside = os.path.realpath(tempfile.mkdtemp(prefix="o", dir="/private/tmp"))
out = f"{outside}/o.sock"
l = socket.socket(socket.AF_UNIX); l.bind(out); l.listen(); l.settimeout(0.5)
marker = f"{root}/marker"; open(marker, "w").close()
for label, rules in (("no socket rules", ""), ("with socket rules", coding_rules(CodingWall((), None, marker), (f"{root}/work", f"{root}/scratch")))):
    text = coding_profile_text("workspace_write", 0, rules)
    code = ("import os, socket, sys\n"
            "try:\n os.link(sys.argv[1], sys.argv[2]); print('link made')\n"
            "except OSError as e: print('link refused', e)\n"
            "try:\n socket.socket(socket.AF_UNIX).connect(sys.argv[2]); print('connect OK')\n"
            "except OSError as e: print('connect refused', e)\n")
    near = f"{root}/work/near-{len(rules)}.sock"
    argv = ["/usr/bin/sandbox-exec", "-p", text, f"-DWORK={root}/work", f"-DSCRATCH={root}/scratch", f"-DSTATE={root}/state", "--", os.path.realpath(sys.executable), "-I", "-c", code, out, near]
    r = subprocess.run(argv, capture_output=True, text=True)
    try:
        l.accept(); accepted = "ACCEPTED"
    except TimeoutError:
        accepted = "no accept"
    ln = subprocess.run(["/usr/bin/sandbox-exec", "-p", text, f"-DWORK={root}/work", f"-DSCRATCH={root}/scratch", f"-DSTATE={root}/state", "--", "/bin/ln", out, near + "x"], capture_output=True, text=True)
    print(f"== {label}: {r.stdout.strip()!r} {r.stderr.strip()[-200:]!r} {accepted}; /bin/ln exit {ln.returncode} {ln.stderr.strip()!r}")
