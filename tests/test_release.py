"""The command that makes a version to download: its steps, and what stops it.

No step runs here. The lines are kept, and the files the tools would have made
are put in place.
"""

import json
from collections.abc import Callable
from pathlib import Path

import pytest

from scripts.pack import release as command
from scripts.pack.release import Release, make

DEVELOPER = "Developer ID Application: Made Up (TEAM123456)"
VERSION = Release("1.5", 12, DEVELOPER, "made-up-key")
SIGNED = '<enclosure sparkle:edSignature="x"/>\n<!-- sparkle-signatures:\nx\n-->'


class Tools:
    """The tools of a Mac, which answer and make what a test says."""

    def __init__(self, status: str = "Accepted", listed: str = SIGNED) -> None:
        self.lines: list[tuple[str, ...]] = []
        self.in_image: dict[str, str] = {}
        self._status = status
        self._listed = listed

    def run(self, *line: str) -> str:
        self.lines.append(line)
        if line[:3] == ("xcrun", "notarytool", "submit"):
            return json.dumps({"status": self._status, "id": "made-up-id"})
        if line[:3] == ("xcrun", "notarytool", "log"):
            return "the made-up reasons"
        if line[0] == "ditto" and line[1] != "-c":
            Path(line[2]).mkdir()
        if line[0] == "hdiutil":
            folder = Path(line[line.index("-srcfolder") + 1])
            self.in_image = {
                path.name: str(path.readlink()) if path.is_symlink() else ""
                for path in folder.iterdir()
            }
            Path(line[-1]).touch()
        if line[0].endswith("generate_appcast"):
            Path(line[line.index("-o") + 1]).write_text(self._listed)
        return ""

    def steps(self) -> list[str]:
        """Each line by its program and what it works on."""
        named = (
            " ".join([Path(line[0]).name, *line[1:3], Path(line[-1]).name])
            for line in self.lines
        )
        return [step for step in named if not step.startswith("ditto")]

    def line(self, wanted: Callable[[tuple[str, ...]], bool]) -> tuple[str, ...]:
        (found,) = (line for line in self.lines if wanted(line))
        return found


def test_a_version_passes_every_check_before_it_is_listed(tmp_path: Path) -> None:
    tools = Tools()
    into = tmp_path / "release"
    into.mkdir()
    (into / "Lamplighter-1.4.dmg").touch()
    make(VERSION, into, tools.run)
    assert [step.split()[0] for step in tools.steps()] == [
        "make",
        "uv",
        "sh",
        "xcrun",
        "xcrun",
        "spctl",
        "hdiutil",
        "codesign",
        "xcrun",
        "xcrun",
        "generate_appcast",
    ]
    sent = [line for line in tools.lines if "notarytool" in line]
    assert [Path(line[3]).name for line in sent] == [
        "Lamplighter.zip",
        "Lamplighter-1.5.dmg",
    ]
    stapled = [line for line in tools.lines if "stapler" in line]
    assert [Path(line[3]).name for line in stapled] == [
        "Lamplighter.app",
        "Lamplighter-1.5.dmg",
    ]
    # An older version left there would get into the list.
    assert {path.name for path in into.iterdir()} == {
        "Lamplighter-1.5.dmg",
        "versions.xml",
    }


def test_the_app_is_packed_with_its_signer_and_the_list_it_reads(
    tmp_path: Path,
) -> None:
    tools = Tools()
    make(VERSION, tmp_path / "release", tools.run)
    packed = tools.line(lambda line: line[0] == "uv")
    words = dict(zip(packed[7::2], packed[8::2], strict=True))
    releases = "https://github.com/atharv6f/lamplighter/releases"
    assert words == {
        "--version": "1.5",
        "--number": "12",
        "--sign": DEVELOPER,
        "--updates": f"{releases}/latest/download/versions.xml",
        "--key": "made-up-key",
    }
    listed = tools.line(lambda line: line[0].endswith("generate_appcast"))
    prefix = listed[listed.index("--download-url-prefix") + 1]
    assert prefix == f"{releases}/download/v1.5/"


def test_the_image_holds_the_app_and_the_way_to_applications(tmp_path: Path) -> None:
    tools = Tools()
    make(VERSION, tmp_path / "release", tools.run)
    assert tools.in_image == {"Lamplighter.app": "", "Applications": "/Applications"}


def test_a_version_apple_refuses_stops_there_and_says_why(tmp_path: Path) -> None:
    tools = Tools(status="Invalid")
    with pytest.raises(SystemExit, match="the made-up reasons"):
        make(VERSION, tmp_path / "release", tools.run)
    assert not [line for line in tools.lines if "stapler" in line]
    assert not list((tmp_path / "release").iterdir())


@pytest.mark.parametrize(
    "listed", ["<item/>", '<enclosure sparkle:edSignature="x"/>', "sparkle-signatures"]
)
def test_a_list_with_a_signature_missing_is_refused(
    tmp_path: Path, listed: str
) -> None:
    with pytest.raises(SystemExit, match="not signed"):
        make(VERSION, tmp_path / "release", Tools(listed=listed).run)


@pytest.mark.parametrize("identity", ["-", "Made on this Mac"])
def test_only_a_developer_id_makes_a_version(
    identity: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def never(*_: object) -> None:
        raise AssertionError("it went on")

    monkeypatch.setattr(command, "make", never)
    words = ["release", "--version", "1.5", "--number", "12", "--key", "k"]
    monkeypatch.setattr("sys.argv", [*words, "--sign", identity])
    with pytest.raises(SystemExit):
        command.main()
    assert "Developer ID" in capsys.readouterr().err


def test_nothing_it_runs_publishes(tmp_path: Path) -> None:
    tools = Tools()
    make(VERSION, tmp_path / "release", tools.run)
    programs = {Path(line[0]).name for line in tools.lines}
    assert not programs & {"gh", "git", "curl", "scp", "rsync"}
