"""How an app built from a checkout gets the signature of the one it replaces."""

import subprocess
from pathlib import Path

import pytest

from scripts.pack import mac_files, sign_like
from scripts.pack.signer import Signer

NAME = "Developer ID Application: Made Up (TEAM123456)"
NEWEST = "A" * 40


@pytest.fixture
def signed(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, ...]]:
    """Write down what would be signed, and find a made-up certificate."""
    lines: list[tuple[str, ...]] = []

    def keep(*line: str) -> str:
        lines.append(line)
        return ""

    def found(name: str, _: object) -> Signer:
        assert name == NAME
        return Signer(NEWEST, "TEAM123456")

    monkeypatch.setattr(mac_files, "run", keep)
    monkeypatch.setattr(sign_like, "find_signer", found)
    return lines


def says(monkeypatch: pytest.MonkeyPatch, status: int, text: str) -> None:
    """Make `codesign` say this of the replaced app, where errors are written."""

    def run(line: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        assert line == ["codesign", "-dvv", "/made-up/Lamplighter.app"]
        return subprocess.CompletedProcess(line, status, "", text)

    monkeypatch.setattr(subprocess, "run", run)


REPLACED = Path("/made-up/Lamplighter.app")


def test_every_part_of_an_app_from_a_checkout_gets_the_certificate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, signed: list[tuple[str, ...]]
) -> None:
    says(monkeypatch, 0, f"Authority={NAME}\nAuthority=Made Up Root\n")
    built = tmp_path / "Lamplighter.app"
    (built / "Contents" / "Frameworks" / "Sparkle.framework").mkdir(parents=True)
    for name in ("Lamplighter Pages.app", "Lamplighter Reminders.app"):
        (built / "Contents" / "Helpers" / name).mkdir(parents=True)
    sign_like.main(built, REPLACED)
    *parts, _ = signed
    # A build from a checkout has no Python inside, which the packing signs.
    assert [str(Path(line[-1]).relative_to(built)) for line in parts] == [
        "Contents/Frameworks/Sparkle.framework/Versions/B/Autoupdate",
        "Contents/Frameworks/Sparkle.framework/Versions/B/Updater.app",
        "Contents/Frameworks/Sparkle.framework",
        "Contents/Helpers/Lamplighter Pages.app",
        "Contents/Helpers/Lamplighter Reminders.app",
        ".",
    ]
    assert all(line[-3:-1] == ("--sign", NEWEST) for line in parts)
    # The small apps keep what they may. The app gives up its exception.
    assert [any("entitlements" in word for word in line) for line in parts] == [
        *(False, False, False, True, True, False)
    ]


def test_an_app_with_no_certificate_leaves_the_build_as_it_is(
    monkeypatch: pytest.MonkeyPatch, signed: list[tuple[str, ...]]
) -> None:
    says(monkeypatch, 0, "Signature=adhoc\nTeamIdentifier=not set\n")
    sign_like.main(Path("/made-up/next/Lamplighter.app"), REPLACED)
    assert signed == []


def test_a_signature_that_cannot_be_read_stops_it(
    monkeypatch: pytest.MonkeyPatch, signed: list[tuple[str, ...]]
) -> None:
    says(monkeypatch, 1, "Made-up: not signed at all.\n")
    with pytest.raises(SystemExit, match="not signed at all"):
        sign_like.main(Path("/made-up/next/Lamplighter.app"), REPLACED)
    assert signed == []
