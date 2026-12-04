"""The screen agents' script starts the server its config's line names, or none.

`uv` is a made-up program that prints a made-up line for `screen field`
and answers each `check-server` as the test says, and the env's Python
prints what it was given, so the server's command line can be read.
"""

import os
import subprocess
from pathlib import Path

from lamplighter.app.code_revision import REPO_ROOT

SCRIPT = REPO_ROOT / "scripts" / "screen_agent.sh"
WEIGHTS = "1" * 64
ADAPTER = "2" * 64
_UV = """#!/bin/sh
echo "uv was asked: $*" >&2
case "$*" in
  *"screen field"*) printf '%s\\n' "$FIELD_LINE"; exit "$FIELD_CODE" ;;
  *"check-server"*) exit "$CHECK_CODE" ;;
esac
"""


def agent(
    tmp_path: Path, *words: str, line: str, code: int = 0, check_code: int = 0
) -> tuple[subprocess.CompletedProcess[str], Path]:
    home = tmp_path / "home"
    python = home / "lamplighter-models" / "screen" / "env" / "bin" / "python"
    python.parent.mkdir(parents=True)
    python.write_text('#!/bin/sh\necho "$0 $*"\n')
    python.chmod(0o755)
    tools = tmp_path / "tools"
    tools.mkdir()
    (tools / "uv").write_text(_UV)
    (tools / "uv").chmod(0o755)
    found = subprocess.run(
        ["/bin/sh", str(SCRIPT), *words],
        env={
            "PATH": f"{tools}{os.pathsep}/usr/bin{os.pathsep}/bin",
            "HOME": str(home),
            "FIELD_LINE": line,
            "FIELD_CODE": str(code),
            "CHECK_CODE": str(check_code),
        },
        capture_output=True,
        text=True,
        check=False,
    )
    return found, home


def test_the_line_s_server_is_started_after_the_harness_checks_it(
    tmp_path: Path,
) -> None:
    found, home = agent(tmp_path, "candidate", line=f"9942 {WEIGHTS} {ADAPTER} 2")
    assert found.returncode == 0, found.stderr
    check = (
        f"uv was asked: run --project {REPO_ROOT} lamplighter screen check-server"
        f" 9942 {WEIGHTS} {ADAPTER} 2\n"
    )
    # Checked by the agent, then again by the server's own script.
    assert found.stderr == (
        f"uv was asked: run --project {REPO_ROOT} lamplighter screen field"
        " --for candidate\n" + check + check
    )
    screen = home / "lamplighter-models" / "screen"
    assert found.stdout.startswith(
        f"{screen}/env/bin/python -I -m mlx_lm.server --host 127.0.0.1 --port 9942"
        f" --model {screen}/bases/{WEIGHTS}"
        f" --adapter-path {screen}/adapters/{ADAPTER}/adapter"
        " --decode-concurrency 2 --prompt-concurrency 2"
    )


def test_a_config_that_serves_no_screen_ends_with_0_and_starts_nothing(
    tmp_path: Path,
) -> None:
    found, _ = agent(tmp_path, "active", line="off")
    assert found.returncode == 0
    assert found.stdout == "No screen is served for the active config.\n"
    assert "check-server" not in found.stderr


def test_a_line_the_harness_refuses_ends_with_0_so_launchd_keeps_it_down(
    tmp_path: Path,
) -> None:
    found, _ = agent(
        tmp_path, "active", line=f"9941 {WEIGHTS} {ADAPTER} 4", check_code=1
    )
    assert found.returncode == 0
    assert found.stdout == (
        "The screen server for the active config was refused; see above.\n"
    )


def test_a_field_that_fails_starts_nothing(tmp_path: Path) -> None:
    found, _ = agent(tmp_path, "active", line=f"9941 {WEIGHTS} {ADAPTER} 4", code=1)
    assert found.returncode == 1
    assert found.stdout == ""
    assert "check-server" not in found.stderr


def test_the_script_takes_exactly_one_word(tmp_path: Path) -> None:
    found, _ = agent(tmp_path, line="off")
    assert found.returncode == 2
    assert "usage:" in found.stderr
    assert found.stdout == ""
