"""Apply one break at a time, run the named tests, expect a failure, restore."""
import json, subprocess, sys, pathlib, os, shutil
spec = json.load(open(sys.argv[1]))
os.chdir(spec.get("root", "/home/user/lamplighter"))
env = dict(os.environ, UV_SYSTEM_CERTS="1"); env.pop("UV_NATIVE_TLS", None)
ok = True
for brk in spec["breaks"]:
    path = pathlib.Path(brk["file"]); orig = path.read_text()
    assert brk["old"] in orig, (brk["name"], "old text not found")
    path.write_text(orig.replace(brk["old"], brk["new"], 1))
    try:
        for c in pathlib.Path("src").rglob("__pycache__"): shutil.rmtree(c, ignore_errors=True)
        try:
            r = subprocess.run(["uv","run","pytest","-q","-x","-p","no:cacheprovider",*brk["tests"]], capture_output=True, text=True, env=env, timeout=brk.get("timeout", 300))
            failed = r.returncode != 0
            last = [l for l in r.stdout.splitlines() if l.strip()][-1:]
        except subprocess.TimeoutExpired:
            failed, last = True, ["timed out: hung"]
        print(("CAUGHT " if failed else "MISSED ") + brk["name"] + " :: " + (last[0] if last else ""))
        ok &= failed
    finally:
        path.write_text(orig)
for c in pathlib.Path("src").rglob("__pycache__"): shutil.rmtree(c, ignore_errors=True)
print("ALL CAUGHT" if ok else "SOME MISSED")
