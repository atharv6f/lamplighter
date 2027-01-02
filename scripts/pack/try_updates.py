"""Temporary: makes versions that each name the next, and a broken last one."""

import base64
import json
import plistlib
import shutil
import subprocess
import sys
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from scripts.pack import mac_files

REPO = Path(__file__).resolve().parents[2]
PACKED = REPO / "mac/build/installed/Lamplighter.app"
SITE, FIRST = Path("/tmp/site"), Path("/tmp/first")
NAME = "Lamplighter Try"


def main() -> None:
    count = int(sys.argv[2])
    key = Ed25519PrivateKey.generate()
    raw = key.private_bytes(
        serialization.Encoding.Raw,
        serialization.PrivateFormat.Raw,
        serialization.NoEncryption(),
    )
    public = base64.b64encode(
        key.public_key().public_bytes(
            serialization.Encoding.Raw, serialization.PublicFormat.Raw
        )
    ).decode()
    Path("/tmp/key").write_text(base64.b64encode(raw).decode())
    (tool,) = list((REPO / "mac").glob("Try/.build/artifacts/**/bin/generate_appcast"))[
        :1
    ]
    python = next(Path("/tmp").glob("packed-python*/python"))
    # The one after the last is broken: its service ends at once.
    for number in range(9, 9 + count + 2):
        make(number, public, python, broken=number == 9 + count + 1, tool=tool)
    print("made")


def make(number: int, public: str, python: Path, broken: bool, tool: Path) -> None:
    folder = FIRST if number == 9 else Path("/tmp/next")
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir()
    app = folder / "Lamplighter.app"
    subprocess.run(["cp", "-cR", str(PACKED), str(app)], check=True)
    contents = app / "Contents"
    shutil.copyfile(
        REPO / "mac/Try/.build/debug/UpdateTry", contents / "MacOS" / "Lamplighter"
    )
    subprocess.run(
        ["install_name_tool", "-add_rpath", "@executable_path/../Frameworks"]
        + [str(contents / "MacOS" / "Lamplighter")],
        check=True,
    )
    note = contents / "Resources/service/build.json"
    note.write_text(json.dumps({**json.loads(note.read_text()), "number": number}))
    if broken:
        main = next(contents.glob("Resources/service/python/lib/*/site-packages"))
        for old in (main / "lamplighter/app/__pycache__").glob("main.*"):
            old.unlink()
        (main / "lamplighter/app/main.py").write_text("def main():\n    return 1\n")
    mac_files.build_programs(REPO / "mac/Front", python, contents, number)
    updates = mac_files.UpdateList(
        f"http://localhost:8123/{number}/appcast.xml", public
    )
    mac_files.finish_info(contents, f"1.{number}", number, NAME, updates)
    path = contents / "Info.plist"
    info = plistlib.loads(path.read_bytes())
    info["NSAppTransportSecurity"] = {"NSAllowsLocalNetworking": True}
    path.write_bytes(plistlib.dumps(info))
    mac_files.sign(app, NAME)
    (SITE / str(number)).mkdir(parents=True)
    if number == 9:
        return
    place = SITE / str(number - 1)
    subprocess.run(
        ["ditto", "-c", "-k", "--keepParent", str(app), str(place / f"v{number}.zip")],
        check=True,
    )
    done = subprocess.run(
        [str(tool), "--ed-key-file", "/tmp/key", "--maximum-deltas", "0"]
        + ["--download-url-prefix", f"http://localhost:8123/{number - 1}/"]
        + ["-o", str(place / "appcast.xml"), str(place)],
        capture_output=True,
        text=True,
        check=False,
    )
    if done.returncode or number == 10:
        print(done.stdout, done.stderr, (place / "appcast.xml").read_text())


if __name__ == "__main__":
    main()
