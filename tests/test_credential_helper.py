"""The credential helper, run as git runs it: through a shell, with a pipe to read."""

import os
import shlex
import subprocess
import sys
from pathlib import Path

import lamplighter.adapters.git_remote.credential_helper as credential_helper
from tests.contract.workspaces import GIT, MADE_UP

HELPER = credential_helper.__file__
GITHUB = "protocol=https\nhost=github.com\npath=example/shop.git\n\n"


def ask(request: str, token: bytes, action: str = "get", helper: str = HELPER) -> str:
    reading, writing = os.pipe()
    os.write(writing, token)
    os.close(writing)
    try:
        command = shlex.join([sys.executable, "-I", helper, str(reading)])
        done = subprocess.run(
            ["sh", "-c", f"{command} {action}"],
            input=request.encode(),
            capture_output=True,
            pass_fds=(reading,),
            check=True,
        )
    finally:
        os.close(reading)
    return done.stdout.decode()


def test_github_over_https_gets_the_token_from_the_pipe() -> None:
    assert ask(GITHUB, b"made-up-token") == (
        "username=x-access-token\npassword=made-up-token\n"
    )


def test_any_other_host_or_protocol_gets_nothing() -> None:
    for request in (
        "protocol=https\nhost=example.com\n\n",
        "protocol=https\nhost=github.com.example.com\n\n",
        "protocol=http\nhost=github.com\n\n",
        "protocol=https\nhost=github.com:8443\n\n",
    ):
        assert ask(request, b"made-up-token") == "", request


def test_only_a_get_is_answered() -> None:
    assert ask(GITHUB, b"made-up-token", "store") == ""
    assert ask(GITHUB, b"made-up-token", "erase") == ""


def test_no_token_or_a_token_on_two_lines_gets_nothing() -> None:
    assert ask(GITHUB, b"") == ""
    assert ask(GITHUB, b"made-up\nusername=someone") == ""


def test_the_helper_runs_from_a_folder_with_a_space_in_its_name(
    tmp_path: Path,
) -> None:
    folder = tmp_path / "a folder"
    folder.mkdir()
    copied = folder / "credential_helper.py"
    copied.write_bytes(Path(HELPER).read_bytes())
    answer = ask(GITHUB, b"made-up-token", helper=str(copied))
    assert answer.endswith("password=made-up-token\n")


def test_git_itself_runs_the_helper_with_the_pipe_it_was_given(
    tmp_path: Path,
) -> None:
    # As the remote sets it: an empty helper first, then this one through
    # a shell, from a folder whose name needs quoting.
    folder = tmp_path / "it's a folder"
    folder.mkdir()
    copied = folder / "credential_helper.py"
    copied.write_bytes(Path(HELPER).read_bytes())
    reading, writing = os.pipe()
    os.write(writing, b"made-up-token")
    os.close(writing)
    try:
        command = "!" + shlex.join([sys.executable, "-I", str(copied), str(reading)])
        options = ["-c", "credential.helper=", "-c", f"credential.helper={command}"]
        done = subprocess.run(
            [GIT, *options, "credential", "fill"],
            input=GITHUB.encode(),
            capture_output=True,
            pass_fds=(reading,),
            env=MADE_UP,
            check=True,
        )
    finally:
        os.close(reading)
    assert done.stdout.decode().endswith("password=made-up-token\n")
