"""Made-up clones for the tests of `service update`, over a real git.

A made-up "upstream" repository takes the new version's commits, and the
clones fetch them. launchctl, uv, make, security and codesign are written down only,
so no test touches launchd, installs packages or builds an app: `make`
leaves a made-up app that says which commit it was built from.
"""

import io
import plistlib
import shutil
import subprocess
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

from lamplighter.adapters import HELPER
from lamplighter.app.app_build import APP
from lamplighter.app.launchd import Ran, run_program
from lamplighter.app.service_commands import MAIN_SETTINGS, Mac

SETTINGS = """\
[models.main]
name = "made-up-model"

[models.backup]
name = "made-up-backup"

[service]
log_level = "info"

[rules]
ask_first = true
"""


def git(folder: Path, *args: str) -> str:
    """Run git in a folder as a made-up author, and give what it printed."""
    line = ["git", "-c", "user.name=Made Up", "-c", "user.email=made@up.invalid"]
    done = subprocess.run(
        [*line, *args], cwd=folder, capture_output=True, text=True, check=True
    )
    return done.stdout


def commit(folder: Path, files: dict[str, str]) -> None:
    """Write files in a repository and commit them."""
    for name, text in files.items():
        (folder / name).write_text(text)
    git(folder, "add", *files)
    git(folder, "commit", "-q", "-m", "made-up change")


def write_app(
    app: Path, revision: str, checkout: str, its_id: str = "made.up", name: str = "Made"
) -> None:
    """Write a made-up built app, whose only file says what it was built from."""
    # A build replaces the app of an earlier one whole.
    shutil.rmtree(app, ignore_errors=True)
    (app / "Contents").mkdir(parents=True)
    said = {
        "CFBundleIdentifier": its_id,
        "CFBundleName": name,
        "LamplighterRevision": revision,
        "LamplighterCheckout": checkout,
    }
    (app / "Contents" / "Info.plist").write_bytes(plistlib.dumps(said))


@dataclass
class Clones:
    """The upstream repository, the clones, and every line the update ran."""

    upstream: Path
    clone: Path
    home: Path
    # The clone the app was built from and runs the update from. The
    # service's own, unless a test gives the app another.
    app_clone: Path
    lines: list[list[str]] = field(default_factory=lambda: list[list[str]]())
    out: io.StringIO = field(default_factory=io.StringIO)
    err: io.StringIO = field(default_factory=io.StringIO)
    # How the new code's check of the settings ends, in any clone or in one.
    check: Ran = Ran(0, "")
    checks: dict[Path, Ran] = field(default_factory=lambda: dict[Path, Ran]())
    make: Ran = Ran(0, "")
    signed: Ran = Ran(0, "Signature=adhoc\n")
    # What the Keychain lists as able to sign.
    certificates: Ran = Ran(0, "     0 valid identities found\n")
    # Whether a built app holds the small app for Reminders.
    has_reminders: bool = False

    def run(self, line: Sequence[str], folder: Path | None, seconds: float) -> Ran:
        self.lines.append(list(line))
        match line[0], line[1]:
            case "git", _:
                return run_program(line, folder, seconds)
            case "uv", "run":
                return self.checks.get(folder or Path(), self.check)
            case "make", _:
                return self._made(line, folder or Path())
            case "codesign", "-dvv":
                return self.signed
            case "security", _:
                return self.certificates
            case _:
                return Ran(0, "")

    def _made(self, line: Sequence[str], folder: Path) -> Ran:
        if self.make.status == 0:
            given = dict(word.split("=", 1) for word in line[2:])
            keys = ("APP_REVISION", "APP_CHECKOUT", "APP_ID", "APP_NAME")
            write_app(folder / APP, *(given[key] for key in keys))
            if self.has_reminders:
                (folder / APP / HELPER).mkdir(parents=True)
        return self.make

    def mac(self) -> Mac:
        return Mac(
            self.home, self.app_clone, 501, self.run, lambda _: None, self.out, self.err
        )

    def programs(self) -> list[str]:
        return [" ".join(line[:2]) for line in self.lines]

    def head(self, folder: Path | None = None) -> str:
        """Give the commit a clone is on, the service's when none is named."""
        return git(folder or self.clone, "rev-parse", "HEAD").strip()

    def settings(self) -> str:
        return (self.clone / MAIN_SETTINGS).read_text()


def made_clones(tmp_path: Path) -> Clones:
    """Make the upstream repository with one commit, and the service's clone of it."""
    upstream = tmp_path / "upstream"
    upstream.mkdir()
    git(upstream, "init", "-q", "-b", "main")
    ignored = "mac/build/\n"
    first = {MAIN_SETTINGS: SETTINGS, "made_up.py": "x = 1\n", ".gitignore": ignored}
    commit(upstream, first)
    git(tmp_path, "clone", "-q", str(upstream), "clone")
    home = tmp_path / "home"
    home.mkdir()
    return Clones(upstream, tmp_path / "clone", home, tmp_path / "clone")


def idle() -> bool:
    """Say, as a service with nothing to do would, that no work runs."""
    return False
