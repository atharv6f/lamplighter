"""What goes into the packed app, and how each part of it is signed.

Apple's own tools are on a Mac only, so the lines given to them are kept here
and not run. The packed app itself is made and started on a Mac.
"""

import json
import plistlib
import tomllib
from pathlib import Path

import pytest

from lamplighter.app.bench_settings import ROLLOUT_RULE, read_rollout_rule
from lamplighter.app.code_place import code_place
from lamplighter.app.link.wire_memory_test import PROBE_SET
from lamplighter.app.probe_set import load_probe_set
from lamplighter.ports import Failure
from scripts.pack import mac_files, python_source
from scripts.pack.mac_files import UpdateList
from scripts.pack.service_agent import put_agent
from scripts.pack.service_folder import (
    LIBRARY,
    PACKAGES,
    Sources,
    Version,
    lay_out,
    packed_settings,
    put_licences,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
DEVELOPER = "Developer ID Application: Made Up (TEAM123456)"
POLICY = "NSUpdateSecurityPolicy"


def put(path: Path, text: str = "") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


@pytest.fixture
def lines(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, ...]]:
    """The lines that would have run."""
    kept: list[tuple[str, ...]] = []

    def keep(*line: str) -> str:
        kept.append(line)
        return ""

    monkeypatch.setattr(mac_files, "run", keep)
    return kept


def test_the_folder_has_the_code_and_none_of_the_parts_nobody_runs(
    tmp_path: Path,
) -> None:
    python = tmp_path / "python" / "lib" / "python3.13"
    for name in ("json/a.py", "test/a.py", "site-packages/old.py", "lib-dynload/x.so"):
        put(python / name)
    put(python / "lib-dynload" / "_tkinter.cpython-313-darwin.so")
    put(python / "config-3.13-darwin" / "Makefile")
    put(python / "sitecustomize.py", "adds folders of its own to every start")
    packages = tmp_path / "packages"
    for name in ("one/a.py", "one/tests/a.py", "bin/tool", "one/__pycache__/a.pyc"):
        put(packages / name)
    service = tmp_path / "Made Up.app" / "Contents" / "Resources" / "service"
    sources = Sources(tmp_path / "python", packages, REPO_ROOT)
    lay_out(service, sources, Version("1.5", 12, "a" * 40))
    library = {
        str(path.relative_to(service / LIBRARY))
        for path in (service / LIBRARY).rglob("*")
        if path.is_file() and "lamplighter" not in path.parts
    }
    assert library == {
        "json/a.py",
        "lib-dynload/x.so",
        "site-packages/one/a.py",
    }
    code = service / PACKAGES / "lamplighter"
    assert (code / "app" / "main.py").is_file()
    assert json.loads((service / "build.json").read_text()) == {
        "version": "1.5",
        "number": 12,
        "commit": "a" * 40,
    }
    # The service finds all of it again by itself.
    files = code_place(code / "app" / "code_place.py").files
    assert files == service / "files"
    assert not isinstance(read_rollout_rule(files / ROLLOUT_RULE), Failure)
    assert not isinstance(load_probe_set(files / PROBE_SET), Failure)


def test_an_installed_app_has_no_model_that_a_script_of_ours_starts() -> None:
    ours = (REPO_ROOT / "lamplighter.toml").read_text()
    plain = tomllib.loads(packed_settings(ours))
    with_server = [m["name"] for m in tomllib.loads(ours)["models"] if "server" in m]
    assert with_server
    names = {model["name"] for model in plain["models"]}
    assert names
    assert not names & set(with_server)
    for route in plain["routes"]:
        assert route["models"]
        assert set(route["models"]) <= names


def test_every_package_s_licence_goes_in_and_one_without_stops_it(
    tmp_path: Path,
) -> None:
    put(tmp_path / "python" / "lib" / "python3.13" / "LICENSE.txt", "python's")
    packages = tmp_path / "packages"
    put(packages / "one-1.0.dist-info" / "LICENSE", "one's")
    put(packages / "two-2.0.dist-info" / "licenses" / "deep" / "MIT.txt", "two's")
    into = tmp_path / "licences"
    put_licences(packages, tmp_path / "python", into)
    assert {
        str(path.relative_to(into)): path.read_text()
        for path in into.rglob("*")
        if path.is_file()
    } == {
        "Python.txt": "python's",
        "one-1.0/LICENSE": "one's",
        "two-2.0/licenses/deep/MIT.txt": "two's",
    }
    put(packages / "three-3.0.dist-info" / "METADATA")
    with pytest.raises(ValueError, match="three-3.0 brings no licence"):
        put_licences(packages, tmp_path / "python", tmp_path / "again")


def test_a_python_with_other_bytes_is_not_unpacked_and_not_kept(tmp_path: Path) -> None:
    cache = tmp_path / "cache"
    name = python_source._NAME  # pyright: ignore[reportPrivateUsage]
    archive = put(cache / name, "not what was asked for")
    with pytest.raises(ValueError, match="other bytes"):
        python_source.fetched_python(cache, tmp_path / "into")
    assert not archive.exists()
    assert not (tmp_path / "into").exists()


def test_compiled_files_move_to_one_folder_and_are_found_from_the_old_place(
    tmp_path: Path, lines: list[tuple[str, ...]]
) -> None:
    library, frameworks = tmp_path / "python3.13", tmp_path / "Frameworks"
    frameworks.mkdir()
    packages = library / "site-packages"
    put(packages / "one" / "_speedups.so", "1")
    put(packages / "two" / "_speedups.so", "2")
    put(packages / "two" / "text.py")
    put(library / "lib-dynload" / "_json.so", "3")
    mac_files.move_compiled(packages, library, frameworks)
    assert {path.name: path.read_text() for path in frameworks.iterdir()} == {
        "one._speedups.so": "1",
        "two._speedups.so": "2",
        "_json.so": "3",
    }
    for old, text in (("one", "1"), ("two", "2")):
        link = packages / old / "_speedups.so"
        # A link by a whole path would break once the app is moved.
        assert not link.readlink().is_absolute()
        assert link.read_text() == text
    assert [line[0] for line in lines] == ["otool"] * 3


def test_two_compiled_files_of_one_name_stop_the_packing(
    tmp_path: Path, lines: list[tuple[str, ...]]
) -> None:
    del lines
    library, frameworks = tmp_path / "python3.13", tmp_path / "Frameworks"
    frameworks.mkdir()
    put(library / "site-packages" / "one" / "libssl.dylib")
    put(library / "site-packages" / "two" / "libssl.dylib")
    with pytest.raises(SystemExit, match="libssl.dylib"):
        mac_files.move_compiled(library / "site-packages", library, frameworks)


def test_a_library_looks_for_the_others_in_the_one_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    library, frameworks = tmp_path / "python3.13", tmp_path / "Frameworks"
    frameworks.mkdir()
    put(library / "site-packages" / "one" / "libone.dylib")
    asked: list[tuple[str, ...]] = []

    def answer(*line: str) -> str:
        asked.append(line)
        return (
            "libone.dylib:\n"
            "\t@loader_path/../lib/libtwo.dylib (compatibility version 1.0.0)\n"
            "\t/usr/lib/libSystem.B.dylib (compatibility version 1.0.0)\n"
        )

    monkeypatch.setattr(mac_files, "run", answer)
    mac_files.move_compiled(library / "site-packages", library, frameworks)
    assert asked[1] == (
        "install_name_tool",
        "-change",
        "@loader_path/../lib/libtwo.dylib",
        "@rpath/libtwo.dylib",
        "-id",
        "@rpath/libone.dylib",
        str(frameworks / "libone.dylib"),
    )


def finished(
    contents: Path, identity: str, updates: UpdateList | None
) -> dict[str, object]:
    made = {
        "CFBundleIdentifier": f"{mac_files.APP_ID}.dev",
        "CFBundleName": "Lamplighter Dev",
        "CFBundleVersion": "1",
        "LamplighterCheckout": "/made/up",
        "Kept": "yes",
    }
    contents.mkdir()
    (contents / "Info.plist").write_bytes(plistlib.dumps(made))
    mac_files.finish_info(contents, "1.5", 12, identity, updates)
    return plistlib.loads((contents / "Info.plist").read_bytes())


def test_a_signed_app_names_who_may_change_it_and_its_plain_python_is_not_one(
    tmp_path: Path,
) -> None:
    info = finished(tmp_path / "Contents", DEVELOPER, None)
    assert info == {
        "CFBundleIdentifier": "io.github.atharv6f.lamplighter",
        "CFBundleName": "Lamplighter",
        "CFBundleVersion": "12",
        "CFBundleShortVersionString": "1.5",
        "Kept": "yes",
        POLICY: {
            "AllowProcesses": {
                "TEAM123456": [
                    "io.github.atharv6f.lamplighter",
                    "org.sparkle-project.Sparkle.Autoupdate",
                    "org.sparkle-project.Sparkle.Updater",
                ]
            }
        },
    }


def test_an_app_looks_for_versions_only_in_a_signed_list(tmp_path: Path) -> None:
    updates = UpdateList("https://example.com/versions.xml", "made-up-key")
    info = finished(tmp_path / "Contents", mac_files.ADHOC, updates)
    assert POLICY not in info
    assert {key: value for key, value in info.items() if key.startswith("SU")} == {
        "SUFeedURL": "https://example.com/versions.xml",
        "SUPublicEDKey": "made-up-key",
        "SURequireSignedFeed": True,
        "SURequireFeedBundleIdentifier": True,
        "SUVerifyUpdateBeforeExtraction": True,
        "SUAllowsPackageUpdates": False,
        "SUEnableAutomaticChecks": False,
        "SUAllowsAutomaticUpdates": False,
    }


@pytest.mark.parametrize(
    ("identity", "team"),
    [(DEVELOPER, "TEAM123456"), ("-", None), ("Made on this Mac", None)],
)
def test_only_a_developer_id_has_a_team(identity: str, team: str | None) -> None:
    assert mac_files.team_of(identity) == team


@pytest.mark.parametrize("identity", ["-", "Made on this Mac"])
def test_a_signature_with_no_team_has_no_hardened_runtime(
    tmp_path: Path, lines: list[tuple[str, ...]], identity: str
) -> None:
    # Under it the program would refuse every library, since none has its team.
    mac_files.sign(made_app(tmp_path), identity)
    for line in lines[:-1]:
        assert line[2] == "--timestamp=none"
        assert "runtime" not in line


def made_app(folder: Path) -> Path:
    contents = folder / "Lamplighter.app" / "Contents"
    sparkle = contents / "Frameworks" / "Sparkle.framework" / "Versions" / "B"
    (sparkle / "XPCServices" / "Installer.xpc").mkdir(parents=True)
    put(contents / "Frameworks" / "_json.so")
    (contents / "Helpers" / "Pages.app").mkdir(parents=True)
    return contents.parent


def test_everything_compiled_is_signed_from_the_inside_out(
    tmp_path: Path, lines: list[tuple[str, ...]]
) -> None:
    app = made_app(tmp_path)
    mac_files.sign(app, DEVELOPER)
    *signed, checked = lines
    assert [str(Path(line[-1]).relative_to(app)) for line in signed] == [
        "Contents/Frameworks/Sparkle.framework/Versions/B/XPCServices/Installer.xpc",
        "Contents/Frameworks/Sparkle.framework/Versions/B/Autoupdate",
        "Contents/Frameworks/Sparkle.framework/Versions/B/Updater.app",
        "Contents/Frameworks/Sparkle.framework",
        "Contents/Frameworks/_json.so",
        "Contents/Helpers/lamplighter-python",
        "Contents/Helpers/lamplighter",
        "Contents/Helpers/Pages.app",
        ".",
    ]
    for line in signed:
        assert line[2:5] == ("--timestamp", "--options", "runtime")
        assert line[-3:-1] == ("--sign", DEVELOPER)
    assert checked[1:4] == ("--verify", "--deep", "--strict")


def test_the_plain_python_has_a_name_that_may_not_change_the_app(
    tmp_path: Path, lines: list[tuple[str, ...]]
) -> None:
    mac_files.sign(made_app(tmp_path), DEVELOPER)
    (python,) = (line for line in lines if line[-1].endswith("lamplighter-python"))
    name = python[python.index("-i") + 1]
    assert name == "io.github.atharv6f.lamplighter.python"
    assert name not in mac_files._MAY_UPDATE  # pyright: ignore[reportPrivateUsage]


def test_the_agent_runs_the_service_inside_the_app_and_names_no_home(
    tmp_path: Path,
) -> None:
    put_agent(tmp_path)
    label = "io.github.atharv6f.lamplighter.service"
    file = tmp_path / "Library" / "LaunchAgents" / f"{label}.plist"
    agent = plistlib.loads(file.read_bytes())
    assert agent["Label"] == label
    assert agent["BundleProgram"] == "Contents/Helpers/lamplighter"
    assert agent["ProgramArguments"] == ["lamplighter", "agent"]
    assert agent["KeepAlive"] == {"SuccessfulExit": False}
    assert agent["Umask"] == 0o077
    assert str(Path.home()) not in file.read_text()
