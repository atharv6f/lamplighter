"""The screen server's script checks its base and adapter, then starts the server.

`uv` and the env's Python are made-up programs that print what they were
given, so the server's flags and environment can be read, and so can the
words the harness's own check was given.
"""

import os
import subprocess
from pathlib import Path

from lamplighter.adapters.mlx_screen.owner import WantedServer, matches
from lamplighter.app.code_revision import REPO_ROOT

SCRIPT = REPO_ROOT / "scripts" / "screen_server.sh"
WEIGHTS = "1" * 64
ADAPTER = "2" * 64
_SAID = """#!/bin/sh
echo "$0 $*"
env | sort
"""


def started(
    tmp_path: Path, *words: str, check_code: int = 0
) -> tuple[subprocess.CompletedProcess[str], Path]:
    home = tmp_path / "home"
    python = home / "lamplighter-models" / "screen" / "env" / "bin" / "python"
    python.parent.mkdir(parents=True)
    python.write_text(_SAID)
    python.chmod(0o755)
    tools = tmp_path / "tools"
    tools.mkdir()
    (tools / "uv").write_text(
        f'#!/bin/sh\necho "uv was asked: $*" >&2\nexit {check_code}\n'
    )
    (tools / "uv").chmod(0o755)
    found = subprocess.run(
        ["/bin/sh", str(SCRIPT), *words],
        env={
            "PATH": f"{tools}{os.pathsep}/usr/bin{os.pathsep}/bin",
            "HOME": str(home),
            "ANTHROPIC_API_KEY": "made-up-key",
        },
        capture_output=True,
        text=True,
        check=False,
    )
    return found, home


def test_the_server_starts_on_loopback_with_its_adapter_and_cache_limit(
    tmp_path: Path,
) -> None:
    found, home = started(tmp_path, "9941", WEIGHTS, ADAPTER, "4")
    assert found.returncode == 0, found.stderr
    line, *env = found.stdout.splitlines()
    screen = home / "lamplighter-models" / "screen"
    assert line == (
        f"{screen}/env/bin/python -I -m mlx_lm.server --host 127.0.0.1 --port 9941"
        f" --model {screen}/bases/{WEIGHTS}"
        f" --adapter-path {screen}/adapters/{ADAPTER}/adapter"
        " --decode-concurrency 4 --prompt-concurrency 4"
        " --prompt-cache-bytes 268435456 --allowed-origins http://127.0.0.1:9941"
    )
    # `env` prints PWD and SHLVL of its own; nothing else of the shell's.
    assert [line for line in env if not line.startswith(("PWD=", "SHLVL=", "_="))] == [
        "HF_HUB_OFFLINE=1",
        f"HOME={home}",
        f"PATH={screen}/env/bin:/usr/bin:/bin",
        "TRANSFORMERS_OFFLINE=1",
    ]


def test_the_server_it_starts_is_the_one_a_run_sends_to(tmp_path: Path) -> None:
    found, home = started(tmp_path, "9941", WEIGHTS, ADAPTER, "4")
    screen = home / "lamplighter-models" / "screen"
    wanted = WantedServer(
        server_dir=f"{screen}/env",
        base=f"{screen}/bases/{WEIGHTS}",
        adapter=f"{screen}/adapters/{ADAPTER}/adapter",
    )
    assert matches(found.stdout.splitlines()[0], wanted)


def test_the_base_alone_starts_with_no_adapter(tmp_path: Path) -> None:
    found, home = started(tmp_path, "9945", WEIGHTS, "none", "4")
    assert found.returncode == 0, found.stderr
    line = found.stdout.splitlines()[0]
    assert "--adapter-path" not in line
    screen = home / "lamplighter-models" / "screen"
    base_alone = WantedServer(f"{screen}/env", f"{screen}/bases/{WEIGHTS}", None)
    assert matches(line, base_alone)


def test_the_harness_checks_the_words_before_the_server_starts(
    tmp_path: Path,
) -> None:
    found, _ = started(tmp_path, "9941", WEIGHTS, ADAPTER, "4")
    assert found.stderr == (
        f"uv was asked: run --project {REPO_ROOT} lamplighter screen check-server"
        f" 9941 {WEIGHTS} {ADAPTER} 4\n"
    )


def test_a_failed_check_starts_no_server(tmp_path: Path) -> None:
    found, _ = started(tmp_path, "9941", WEIGHTS, ADAPTER, "4", check_code=1)
    assert found.returncode == 1
    assert found.stdout == ""


def test_the_script_takes_exactly_four_words(tmp_path: Path) -> None:
    found, _ = started(tmp_path, "9941", WEIGHTS, ADAPTER)
    assert found.returncode == 2
    assert "usage:" in found.stderr
    assert found.stdout == ""
