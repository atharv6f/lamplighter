"""The `[code]` settings: their defaults, each rule, and their place among the rest."""

import re
import shutil
import stat
import subprocess
import tomllib
from pathlib import Path
from typing import Any

import pytest

from lamplighter.app.code_settings import (
    CodeRepo,
    CodeSettings,
    read_code,
    rules_of_repo,
)
from lamplighter.app.config import read_place
from lamplighter.app.config_record import config_from_record, config_record
from lamplighter.ports import TestRules, is_branch_name
from tests.config_kit import loaded, settings_file
from tests.settings_text import GOOD

ROOT = Path(__file__).parents[1]
GIT = shutil.which("git") or "/usr/bin/git"


class Home:
    """A made-up home folder with a source repository and two programs in it."""

    def __init__(self, folder: Path) -> None:
        self.path = folder / "home"
        self.source = self.path / "code" / "notes-app"
        (self.source / ".git").mkdir(parents=True)
        self.git = self._program("git")
        self.uv = self._program("uv")
        self.taken = {
            "store.dir": str(self.path / ".lamplighter"),
            "tools.work_dir": str(self.path / "made-up-work"),
            "tools.scratch_dir": str(self.path / "made-up-scratch"),
            "checks.scratch_dir": str(self.path / "made-up-checks"),
        }
        self.protected = {
            "the settings file's folder": str(self.path / "made-up-settings"),
            "the checkout": str(self.path / "src" / "lamplighter"),
        }

    def _program(self, name: str) -> str:
        program = self.path / "bin" / name
        program.parent.mkdir(parents=True, exist_ok=True)
        program.write_text("#!/bin/sh\n")
        program.chmod(stat.S_IRWXU)
        return str(program)

    def table(self, **code: Any) -> dict[str, Any]:
        """Give a `[code]` table with one repository, changed by `code`."""
        repo: dict[str, Any] = {"name": "notes-app", "path": "~/code/notes-app"}
        repo["test_command"] = ["uv", "run", "--frozen", "pytest", "-q"]
        table: dict[str, Any] = {"git": self.git, "uv": self.uv, "repos": [repo]}
        return {**table, **code}

    def repo(self, **changed: Any) -> dict[str, Any]:
        """Give a `[code]` table whose one repository is changed by `changed`."""
        table = self.table()
        table["repos"] = [{**table["repos"][0], **changed}]
        return table

    def read(self, table: dict[str, Any]) -> CodeSettings | None:
        return read_code(table, self.path, self.taken, self.protected)


@pytest.fixture
def home(tmp_path: Path) -> Home:
    return Home(tmp_path)


def refused(home: Home, table: dict[str, Any]) -> str:
    with pytest.raises(ValueError) as raised:
        home.read(table)
    return str(raised.value)


def test_no_code_table_gives_no_code_settings(home: Home) -> None:
    assert read_code(None, home.path, home.taken, home.protected) is None


def test_a_table_with_only_what_is_needed_takes_every_default(home: Home) -> None:
    settings = home.read(home.table())
    assert settings == CodeSettings(
        dir=str((home.path / "lamplighter-code").resolve()),
        git=home.git,
        uv=home.uv,
        author="Lamplighter <lamplighter@localhost.invalid>",
        max_lines=1000,
        max_files=50,
        max_steps=80,
        max_seconds=3600,
        max_tokens=10_000_000,
        max_micro_dollars=3_000_000,
        repos=(
            CodeRepo(
                name="notes-app",
                path=str(home.source.resolve()),
                default_branch="main",
                remote=None,
                github=None,
                protected=(
                    "tests",
                    "pyproject.toml",
                    "uv.lock",
                    "uv.toml",
                    ".python-version",
                    "setup.py",
                    "setup.cfg",
                    "pytest.ini",
                    ".pytest.ini",
                    "pytest.toml",
                    ".pytest.toml",
                    "tox.ini",
                    "Makefile",
                ),
                runner_files=("conftest.py", "sitecustomize.py", "usercustomize.py"),
                test_command=("uv", "run", "--frozen", "pytest", "-q"),
                test_seconds=900,
                env="none",
                loopback=False,
                record=(),
            ),
        ),
    )


def test_every_setting_given_is_kept(home: Home) -> None:
    table = home.table(
        dir="~/elsewhere",
        author="Sam Example <sam@example.invalid>",
        max_lines=10,
        max_files=2,
        max_steps=5,
        max_seconds=60,
        max_tokens=1000,
        max_dollars=0.5,
    )
    table["repos"][0] |= {
        "default_branch": "trunk",
        "remote": "https://example.invalid/sam/notes-app.git",
        "github": "sam/notes-app",
        "protected": ["tests"],
        "runner_files": ["conftest.py"],
        "test_seconds": 30,
        "env": "uv",
        "loopback": True,
        "record": ["notes"],
    }
    settings = home.read(table)
    assert settings is not None
    assert settings.dir == str((home.path / "elsewhere").resolve())
    assert (settings.author, settings.max_lines, settings.max_micro_dollars) == (
        "Sam Example <sam@example.invalid>",
        10,
        500_000,
    )
    (repo,) = settings.repos
    assert (repo.default_branch, repo.github, repo.env, repo.record) == (
        "trunk",
        "sam/notes-app",
        "uv",
        ("notes",),
    )
    assert (repo.protected, repo.loopback, repo.test_seconds) == (("tests",), True, 30)


@pytest.mark.parametrize(
    ("changed", "says"),
    [
        ({"colour": "blue"}, "code has a key it does not know: colour"),
        ({"max_lines": 0}, "code.max_lines must be from 1 to 100,000"),
        ({"max_lines": 100_001}, "code.max_lines must be from 1 to 100,000"),
        ({"max_files": 10_001}, "code.max_files must be from 1 to 10,000"),
        ({"max_steps": 0}, "code.max_steps must be at least 1"),
        ({"max_seconds": 0}, "code.max_seconds must be at least 1"),
        ({"max_tokens": 0}, "code.max_tokens must be at least 1"),
        ({"max_dollars": 0.0}, "code.max_dollars must be a number above 0"),
        ({"max_dollars": 1e-9}, "code.max_dollars must be a number above 0"),
        ({"max_dollars": float("inf")}, "code.max_dollars must be a number above 0"),
        ({"max_dollars": float("nan")}, "code.max_dollars must be a number above 0"),
        ({"max_dollars": True}, "code.max_dollars must be a number above 0"),
        ({"max_dollars": "3"}, "code.max_dollars must be a number above 0"),
        ({"max_lines": True}, "code: expected int, got bool"),
        ({"author": "Sam"}, "code.author must be 'Name <address>'"),
        ({"author": "Sam <sam@x.invalid>\t"}, "code.author must be 'Name <address>'"),
        ({"author": "Sam\x85 <sam@x.invalid>"}, "code.author must be"),
        ({"author": "Sam\u2028X <sam@x.invalid>"}, "code.author must be"),
        ({"author": "Sam\u200bX <sam@x.invalid>"}, "code.author must be"),
        ({"author": "   <sam@x.invalid>"}, "code.author must be"),
        ({"author": "S" * 187 + " <s@x.invalid>"}, "code.author must be"),
        ({"repos": {"name": "x"}}, "code.repos must be a list of tables"),
        ({"git": "git"}, "code.git must be an absolute path"),
    ],
)
def test_a_code_setting_that_breaks_its_rule_is_refused(
    home: Home, changed: dict[str, Any], says: str
) -> None:
    assert says in refused(home, home.table(**changed))


def test_a_whole_number_of_dollars_and_the_longest_author_are_taken(
    home: Home,
) -> None:
    author = "S" * 186 + " <s@x.invalid>"
    settings = home.read(home.table(max_dollars=3, author=author))
    assert settings is not None
    assert (settings.max_micro_dollars, len(author)) == (3_000_000, 200)


def test_a_git_that_is_not_there_is_left_for_the_service_to_say(home: Home) -> None:
    # A Mac without git still chats, so the settings are taken.
    assert home.read(home.table(git="/no/such/git")) is not None


def test_uv_is_checked_only_when_a_repository_asks_for_it(home: Home) -> None:
    assert home.read(home.table(uv="/no/such/uv")) is not None
    table = home.repo(env="uv")
    table["uv"] = "/no/such/uv"
    assert "code.uv must be the absolute path of a program" in refused(home, table)


def test_a_table_with_nothing_in_it_is_enough_to_code(home: Home) -> None:
    settings = home.read({})
    assert settings is not None and settings.repos == ()
    assert settings.author == "Lamplighter <lamplighter@localhost.invalid>"


@pytest.mark.parametrize(
    ("changed", "says"),
    [
        ({"colour": "blue"}, "code.repos[0] has a key it does not know: colour"),
        ({"name": "Notes"}, "a name is 1 to 40 of a-z"),
        ({"name": "1notes"}, "a name is 1 to 40 of a-z"),
        ({"name": "n" * 41}, "a name is 1 to 40 of a-z"),
        ({"name": "list"}, "'list': lamplighter code takes that name as a command"),
        ({"name": "diff"}, "'diff': lamplighter code takes that name as a command"),
        (
            {"name": "discard"},
            "'discard': lamplighter code takes that name as a command",
        ),
        ({"path": "code/notes-app"}, "path must start with ~/ or /"),
        ({"path": "~/code"}, "holds no .git"),
        ({"default_branch": "a..b"}, "is not a branch name"),
        ({"remote": "http://example.invalid/r.git"}, "remote must be https://"),
        ({"remote": "https://sam@example.invalid/r.git"}, "remote must be https://"),
        ({"remote": "https://example.invalid:8443/r.git"}, "remote must be https://"),
        ({"remote": "https://example.invalid:x/r.git"}, "remote must be https://"),
        ({"remote": "https:///r.git"}, "remote must be https://"),
        ({"remote": "https://exa\nmple.invalid/r.git"}, "remote must be https://"),
        ({"remote": "https://example.invalid/r\t.git"}, "remote must be https://"),
        ({"github": "notes-app"}, "github must be owner/name"),
        ({"github": "sam/.."}, "github must be owner/name"),
        ({"github": "sam/."}, "github must be owner/name"),
        ({"protected": ["../up"]}, "protected holds '../up'"),
        ({"protected": ["/etc"]}, "protected holds '/etc'"),
        ({"protected": ["a/.git/b"]}, "protected holds 'a/.git/b'"),
        ({"protected": [".GIT"]}, "protected holds '.GIT'"),
        ({"protected": ["a//b"]}, "protected holds 'a//b'"),
        ({"protected": [""]}, "protected holds ''"),
        ({"protected": ["/"]}, "protected holds '/'"),
        ({"protected": ["./x"]}, "protected holds './x'"),
        ({"protected": ["p"] * 101}, "protected holds at most 100 paths"),
        ({"record": ["notes/../.."]}, "record holds 'notes/../..'"),
        ({"record": ["r"] * 21}, "record holds at most 20 paths"),
        ({"runner_files": ["sub/conftest.py"]}, "runner_files holds 'sub/conftest.py'"),
        ({"runner_files": [""]}, "runner_files holds ''"),
        ({"runner_files": ["c.py"] * 21}, "runner_files holds at most 20 names"),
        ({"test_command": []}, "test_command is 1 to 32 words"),
        ({"test_command": ["", "-q"]}, "test_command is 1 to 32 words"),
        ({"test_command": ["pytest"] * 33}, "test_command is 1 to 32 words"),
        ({"test_command": "pytest -q"}, "code.repos[0]: expected list, got str"),
        ({"test_seconds": 29}, "test_seconds must be from 30 to 3,600"),
        ({"test_seconds": 3_601}, "test_seconds must be from 30 to 3,600"),
        ({"env": "pip"}, "'pip' is not one of"),
    ],
)
def test_a_repository_setting_that_breaks_its_rule_is_refused(
    home: Home, changed: dict[str, Any], says: str
) -> None:
    assert says in refused(home, home.repo(**changed))


@pytest.mark.parametrize("needed", ["name", "path", "test_command"])
def test_a_repository_without_a_needed_setting_is_refused(
    home: Home, needed: str
) -> None:
    table = home.table()
    del table["repos"][0][needed]
    assert f"code.repos[0] needs {needed}" in refused(home, table)


def test_a_protected_folder_may_end_with_a_slash(home: Home) -> None:
    settings = home.read(home.repo(protected=["tests/", "pyproject.toml"]))
    assert settings is not None
    assert settings.repos[0].protected == ("tests/", "pyproject.toml")


def test_two_repositories_of_one_name_are_refused(home: Home) -> None:
    table = home.table()
    table["repos"] *= 2
    assert "'notes-app' is named twice" in refused(home, table)


def test_a_repository_inside_another_is_refused(home: Home) -> None:
    (home.source / "inner" / ".git").mkdir(parents=True)
    table = home.table()
    inner = {**table["repos"][0], "name": "inner", "path": f"{home.source}/inner"}
    table["repos"].append(inner)
    assert "code.repos 'inner' is inside 'notes-app'" in refused(home, table)


@pytest.mark.parametrize("folder", ["~", "/elsewhere", "~/.."])
def test_a_folder_of_copies_that_is_not_under_the_home_folder_is_refused(
    home: Home, folder: str
) -> None:
    says = refused(home, home.table(dir=folder))
    assert "code.dir must be a folder under your home folder" in says


@pytest.mark.parametrize(
    ("folder", "synced"),
    [
        ("~/Documents/code", "Documents"),
        ("~/Desktop/c", "Desktop"),
        ("~/Downloads/c", "Downloads"),
        ("~/Library/Mobile Documents/c", "Library/Mobile Documents"),
        ("~/Library/CloudStorage/Dropbox/c", "Library/CloudStorage"),
        # The Mac's disk takes another case as the same name.
        ("~/documents/code", "Documents"),
        ("~/DESKTOP", "Desktop"),
    ],
)
def test_a_folder_of_copies_in_a_folder_a_sync_tool_copies_is_refused(
    home: Home, folder: str, synced: str
) -> None:
    says = refused(home, home.table(dir=folder))
    assert f"code.dir is inside ~/{synced}" in says


@pytest.mark.parametrize(
    ("folder", "says"),
    [
        ("~/.lamplighter/code", "code.dir must not be store.dir"),
        ("~/made-up-work", "code.dir must not be tools.work_dir"),
        ("~/made-up-scratch/inner", "code.dir must not be tools.scratch_dir"),
        ("~/made-up-checks", "code.dir must not be checks.scratch_dir"),
        ("~/.Lamplighter/code", "code.dir must not be store.dir"),
        ("~/MADE-UP-WORK", "code.dir must not be tools.work_dir"),
    ],
)
def test_a_folder_of_copies_in_a_folder_a_run_writes_is_refused(
    home: Home, folder: str, says: str
) -> None:
    assert says in refused(home, home.table(dir=folder))


@pytest.mark.parametrize(
    ("folder", "says"),
    [
        ("~/made-up-settings/code", "must not be the settings file's folder"),
        ("~/src/lamplighter/copies", "must not be the checkout"),
        ("~/src", "must not be the checkout"),
        ("~/SRC/Lamplighter", "must not be the checkout"),
    ],
)
def test_a_folder_of_copies_in_or_around_a_folder_no_run_changes_is_refused(
    home: Home, folder: str, says: str
) -> None:
    # Every change in a copy there would be refused as a protected path.
    assert f"code.dir {says}" in refused(home, home.table(dir=folder))


def test_the_checkout_and_the_settings_folder_may_be_repositories(home: Home) -> None:
    # A repository is only read: each copy of it is made elsewhere.
    table = home.table()
    for name, place in (
        ("lamplighter", home.protected["the checkout"]),
        ("settings", home.protected["the settings file's folder"]),
    ):
        (Path(place) / ".git").mkdir(parents=True)
        table["repos"].append({**table["repos"][0], "name": name, "path": place})
    read = home.read(table)
    assert read is not None and len(read.repos) == 3


def test_a_folder_of_copies_that_holds_a_folder_a_run_writes_is_refused(
    home: Home,
) -> None:
    home.taken["tools.work_dir"] = str(home.path / "copies" / "work")
    assert "code.dir must not be tools.work_dir" in refused(
        home, home.table(dir="~/copies")
    )


@pytest.mark.parametrize(
    ("folder", "says"),
    [
        ("~/code/notes-app/copies", "code.dir and it overlap"),
        ("~/code", "code.dir and it overlap"),
    ],
)
def test_a_folder_of_copies_in_or_around_a_repository_is_refused(
    home: Home, folder: str, says: str
) -> None:
    assert says in refused(home, home.table(dir=folder))


@pytest.mark.parametrize(
    "taken", ["store.dir", "tools.work_dir", "tools.scratch_dir", "checks.scratch_dir"]
)
def test_a_repository_in_a_folder_a_run_writes_is_refused(
    home: Home, taken: str
) -> None:
    source = Path(home.taken[taken]) / "notes-app"
    (source / ".git").mkdir(parents=True)
    says = refused(home, home.repo(path=str(source)))
    assert f"code.repos 'notes-app' is inside {taken}" in says


def test_a_repository_that_holds_a_folder_a_run_writes_is_taken(home: Home) -> None:
    home.taken["tools.work_dir"] = str(home.source / "work")
    assert home.read(home.table()) is not None


def test_a_repository_inside_another_by_another_case_is_refused(home: Home) -> None:
    # Two folders on this disk, one folder on the Mac's.
    inner = home.path / "Code" / "notes-app" / "inner"
    (inner / ".git").mkdir(parents=True)
    table = home.table()
    table["repos"].append({**table["repos"][0], "name": "inner", "path": str(inner)})
    assert "code.repos 'inner' is inside 'notes-app'" in refused(home, table)


def test_a_folder_of_copies_in_another_unicode_form_of_the_store_is_refused(
    home: Home,
) -> None:
    home.taken["store.dir"] = str(home.path / "caf\u00e9")
    says = refused(home, home.table(dir="~/cafe\u0301/copies"))
    assert "code.dir must not be store.dir" in says


def test_a_repository_in_a_synced_folder_is_refused(home: Home) -> None:
    source = home.path / "Documents" / "notes-app"
    (source / ".git").mkdir(parents=True)
    assert "inside ~/Documents" in refused(home, home.repo(path=str(source)))


def test_a_folder_reached_through_a_link_is_read_as_the_real_place(home: Home) -> None:
    (home.path / "real-copies").mkdir()
    (home.path / "copies").symlink_to(home.path / "real-copies")
    settings = home.read(home.table(dir="~/copies"))
    assert settings is not None and settings.dir == str(home.path / "real-copies")
    # A link that leads into a synced folder is that folder.
    (home.path / "Documents").mkdir()
    (home.path / "into-documents").symlink_to(home.path / "Documents")
    assert "inside ~/Documents" in refused(home, home.table(dir="~/into-documents"))


BRANCHES = [
    "main",
    "feature/one",
    "release-1.2",
    "a.b",
    "@",
    "-main",
    "a..b",
    "a b",
    "a~b",
    "a^b",
    "a:b",
    "a?b",
    "a*b",
    "a[b",
    "a\\b",
    "a\x01b",
    "a\x7fb",
    "a@{b",
    "a//b",
    "a/",
    "a.",
    ".a",
    "a/.b",
    "a.lock",
    "a.lock/b",
    "/a",
    "",
    "HEAD",
    "@b",
    "a@b",
    "é",
]


@pytest.mark.parametrize("name", BRANCHES)
def test_a_branch_name_is_taken_exactly_when_git_takes_it(name: str) -> None:
    git = subprocess.run(
        [GIT, "check-ref-format", "--branch", name], capture_output=True
    )
    # `@` is refused on purpose, though git takes it.
    assert is_branch_name(name) == (git.returncode == 0 and name != "@"), name


def test_the_settings_file_reads_code_into_the_config_and_the_place(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = Home(tmp_path)
    monkeypatch.setenv("HOME", str(home.path))
    text = GOOD + _code_text(home.git, home.uv)
    config = loaded(tmp_path, text)
    place = read_place(settings_file(tmp_path, text))
    assert config.code is not None and config.code == place.code
    assert [repo.name for repo in config.code.repos] == ["notes-app"]
    # A place setting: a stored config keeps none of it, and gets the
    # place's when it runs.
    record = config_record(config)
    assert "code" not in str(record["settings"])
    assert config_from_record(record, place).code == place.code
    assert loaded(tmp_path).code is None


@pytest.mark.parametrize(
    ("folder", "taken"),
    [
        ("~/.lamplighter", "store.dir"),
        ("~/made-up-work", "tools.work_dir"),
        ("~/made-up-scratch", "tools.scratch_dir"),
        ("~/made-up-checks", "checks.scratch_dir"),
    ],
)
def test_the_settings_file_refuses_code_in_a_folder_a_run_writes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, folder: str, taken: str
) -> None:
    home = Home(tmp_path)
    monkeypatch.setenv("HOME", str(home.path))
    text = GOOD + _code_text(home.git, home.uv).replace(
        "[code]\n", f'[code]\ndir = "{folder}/copies"\n'
    )
    with pytest.raises(ValueError, match=f"code.dir must not be {taken}"):
        loaded(tmp_path, text)
    with pytest.raises(ValueError, match=f"code.dir must not be {taken}"):
        read_place(settings_file(tmp_path, text))


def test_the_settings_file_refuses_code_in_the_settings_files_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = Home(tmp_path)
    # The home folder holds the settings file's folder, `settings/`.
    monkeypatch.setenv("HOME", str(tmp_path))
    text = GOOD + _code_text(home.git, home.uv).replace(
        "[code]\n", '[code]\ndir = "~/settings/copies"\n'
    ).replace("~/code/notes-app", "~/home/code/notes-app")
    says = "code.dir must not be the settings file's folder"
    with pytest.raises(ValueError, match=says):
        loaded(tmp_path, text)
    with pytest.raises(ValueError, match=says):
        read_place(settings_file(tmp_path, text))


@pytest.mark.parametrize(
    ("folder", "protected"),
    [("~/own", "context.own_dir"), ("~/lamplighter-bench", "the bench's folder")],
)
def test_the_settings_file_refuses_code_in_your_own_folder_or_the_bench_s(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, folder: str, protected: str
) -> None:
    # Every change in a copy there would be refused as a protected path.
    home = Home(tmp_path)
    # The home folder holds your own folder, `own/`, as the kit makes it.
    monkeypatch.setenv("HOME", str(tmp_path))
    text = GOOD + _code_text(home.git, home.uv).replace(
        "[code]\n", f'[code]\ndir = "{folder}/copies"\n'
    ).replace("~/code/notes-app", "~/home/code/notes-app")
    says = f"code.dir must not be {protected}"
    with pytest.raises(ValueError, match=says):
        loaded(tmp_path, text)
    with pytest.raises(ValueError, match=says):
        read_place(settings_file(tmp_path, text))


def test_the_example_in_lamplighter_toml_reads_once_its_signs_are_taken_away(
    tmp_path: Path,
) -> None:
    home = Home(tmp_path)
    text = (ROOT / "lamplighter.toml").read_text()
    # The table is in use as it is; its one repository is an example.
    table_text = text[text.index("\n[code]\n") :]
    start = table_text.index("# [[code.repos]]")
    example = re.sub(r"^# ?", "", table_text[start:], flags=re.MULTILINE)
    lines = [table_text[:start], example]
    programs = "\n".join(lines).replace("/opt/homebrew/bin/", f"{home.path}/bin/")
    table = tomllib.loads(programs)
    settings = home.read(table["code"])
    assert settings is not None and len(settings.repos) == 1


def _code_text(git: str, uv: str) -> str:
    return f"""
[code]
git = "{git}"
uv = "{uv}"

[[code.repos]]
name = "notes-app"
path = "~/code/notes-app"
test_command = ["uv", "run", "--frozen", "pytest", "-q"]
"""


def test_a_repositorys_test_rules_take_its_entry_and_the_caps(home: Home) -> None:
    table = home.repo(
        test_command=["python", "-m", "pytest", "-q"],
        protected=["tests"],
        record=["shop"],
        loopback=True,
    )
    settings = home.read({**table, "max_lines": 200, "max_files": 7})
    assert settings is not None
    (repo,) = settings.repos
    assert rules_of_repo(repo, settings) == TestRules(
        repo="notes-app",
        command=("python", "-m", "pytest", "-q"),
        seconds=900,
        protected=("tests",),
        runner_files=("conftest.py", "sitecustomize.py", "usercustomize.py"),
        modules=("pytest",),
        env="none",
        loopback=True,
        record=("shop",),
        max_lines=200,
        max_files=7,
    )


@pytest.mark.parametrize(
    ("command", "modules"),
    [
        (["uv", "run", "--frozen", "pytest", "-q"], ()),
        (["python", "-m", "unittest", "discover"], ("unittest",)),
        (["python3", "-mpytest"], ("pytest",)),
        (["python", "-m", "tools.run_tests"], ("tools",)),
        (["python", "-m", "pytest", "-m", "pytest"], ("pytest",)),
        (["python", "-m"], ()),
    ],
)
def test_the_modules_are_the_names_the_command_runs_with_m(
    home: Home, command: list[str], modules: tuple[str, ...]
) -> None:
    settings = home.read(home.repo(test_command=command))
    assert settings is not None
    assert rules_of_repo(settings.repos[0], settings).modules == modules
