"""The local model script checks the weights, then starts each server with its flags.

The servers and `uv` are made-up programs that print what they were given,
so the flags and the environment each server starts with can be read.
"""

import os
import subprocess
from pathlib import Path

import pytest

from lamplighter.app.code_revision import REPO_ROOT

SCRIPT = REPO_ROOT / "scripts" / "local_model.sh"
WEIGHTS_HASH = "0" * 64
# What `models field` answers for the made-up entry, by field.
FIELDS = {
    "weights_sha256": WEIGHTS_HASH,
    "server": "llama.cpp b12826",
    "server_dir": "~/lamplighter-models/server",
    "base_url": "http://127.0.0.1:9931",
    "model": "local",
    "window": "65536",
    "concurrent_requests": "2",
    "thinking_cap": "none",
}
_SAID = """#!/bin/sh
echo "ARGS: $*"
env | sort
"""


def made_up_uv(tools: Path, fields: dict[str, str], weights_hash: str) -> None:
    answers = "\n".join(
        f'  *" {name}") echo "{value}" ;;' for name, value in fields.items()
    )
    (tools / "uv").write_text(
        "#!/bin/sh\n"
        'case "$*" in\n'
        f'  *" weights-hash "*) echo "{weights_hash}" ;;\n'
        f"{answers}\n"
        '  *) echo "made-up uv was asked: $*" >&2; exit 9 ;;\n'
        "esac\n"
    )
    (tools / "uv").chmod(0o755)


def started(
    tmp_path: Path,
    weights: str = "Qwen3.6-35B-A3B-Q4_K_M.gguf",
    weights_hash: str = WEIGHTS_HASH,
    unknown: str = "",
    said: str = _SAID,
    **changes: str,
) -> subprocess.CompletedProcess[str]:
    home = tmp_path / "home"
    for program in (
        "server/bin/llama-server",
        "server/.venv/bin/vllm",
        "server/.venv/bin/mlx_lm.server",
    ):
        path = home / "lamplighter-models" / program
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(said)
        path.chmod(0o755)
    tools = tmp_path / "tools"
    tools.mkdir(exist_ok=True)
    fields = {**FIELDS, **changes}
    fields.pop(unknown, None)
    made_up_uv(tools, fields, weights_hash)
    # A bare name is a made-up path; a full path is a folder the test made.
    where = weights if weights.startswith("/") else f"/made-up/{weights}"
    return subprocess.run(
        ["/bin/sh", str(SCRIPT), "made-up.toml", "local", where],
        env={
            "PATH": f"{tools}{os.pathsep}/usr/bin{os.pathsep}/bin",
            "HOME": str(home),
            "ANTHROPIC_API_KEY": "made-up-key",
        },
        capture_output=True,
        text=True,
        check=False,
    )


def args_and_env(found: subprocess.CompletedProcess[str]) -> tuple[str, list[str]]:
    assert found.returncode == 0, found.stderr
    first, *env = found.stdout.splitlines()
    return first, env


def test_llama_server_starts_on_loopback_with_a_window_for_each_slot(
    tmp_path: Path,
) -> None:
    args, env = args_and_env(started(tmp_path))
    weights = "/made-up/Qwen3.6-35B-A3B-Q4_K_M.gguf"
    assert args == (
        f"ARGS: --host 127.0.0.1 --port 9931 -m {weights} --alias local --jinja"
        " -np 2 -c 131072 --no-webui"
        " --temp 0.6 --top-p 0.95 --top-k 20 --min-p 0 --cache-ram 0"
    )
    home = tmp_path / "home"
    server_bin = home / "lamplighter-models" / "server" / "bin"
    # `env` prints PWD and SHLVL of its own; nothing else of the shell's.
    assert [line for line in env if not line.startswith(("PWD=", "SHLVL=", "_="))] == [
        "HF_HUB_OFFLINE=1",
        f"HOME={home}",
        f"PATH={server_bin}:/usr/bin:/bin",
        "TRANSFORMERS_OFFLINE=1",
    ]


def started_from_folder(
    tmp_path: Path, *parts: str
) -> subprocess.CompletedProcess[str]:
    folder = tmp_path / "Qwen4-35B-A3B-UD-Q4_K_M"
    folder.mkdir()
    for part in parts:
        (folder / part).write_text("")
    return started(tmp_path, str(folder))


def test_qwen4_is_given_its_first_part_a_prompt_cache_and_its_drafting_head(
    tmp_path: Path,
) -> None:
    first = "Qwen4-35B-A3B-UD-Q4_K_M-00001-of-00002.gguf"
    second = "Qwen4-35B-A3B-UD-Q4_K_M-00002-of-00002.gguf"
    args, _ = args_and_env(started_from_folder(tmp_path, second, first))
    folder = tmp_path / "Qwen4-35B-A3B-UD-Q4_K_M"
    assert args == (
        f"ARGS: --host 127.0.0.1 --port 9931 -m {folder}/{first} --alias local"
        " --jinja -np 2 -c 131072 --no-webui"
        " --temp 1.0 --top-p 0.95 --top-k 20 --min-p 0"
        " --cache-ram 4096 --spec-type draft-mtp --spec-draft-n-max 2"
    )


def test_a_thinking_cap_reaches_llama_server_with_its_note(tmp_path: Path) -> None:
    # One argument a line, so the note is seen to arrive as one argument.
    each = '#!/bin/sh\nprintf "%s\\n" "$@"\n'
    found = started(tmp_path, said=each, thinking_cap="8192")
    assert found.returncode == 0, found.stderr
    assert found.stdout.splitlines()[-4:] == [
        "--reasoning-budget",
        "8192",
        "--reasoning-budget-message",
        "Considering the limited time, I have to give the solution based on the"
        " thinking directly now.",
    ]


def test_llama_server_is_given_the_one_file_of_a_folder(tmp_path: Path) -> None:
    args, _ = args_and_env(started_from_folder(tmp_path, "Qwen3-4B-Q4_K_M.gguf"))
    folder = tmp_path / "Qwen4-35B-A3B-UD-Q4_K_M"
    assert f"-m {folder}/Qwen3-4B-Q4_K_M.gguf --alias local" in args


@pytest.mark.parametrize(
    "weights",
    [("Qwen4-00001-of-00002.gguf", "Qwen4-00002-of-00002.gguf"), ("Qwen4.gguf",)],
)
def test_llama_server_is_given_the_file_a_model_sees_with(
    tmp_path: Path, weights: tuple[str, ...]
) -> None:
    found = started_from_folder(tmp_path, *weights, "mmproj-F16.gguf")
    args, _ = args_and_env(found)
    folder = tmp_path / "Qwen4-35B-A3B-UD-Q4_K_M"
    assert f"-m {folder}/{weights[0]} --alias local" in args
    assert args.endswith(f" --mmproj {folder}/mmproj-F16.gguf")


def test_two_files_to_see_with_are_refused(tmp_path: Path) -> None:
    found = started_from_folder(tmp_path, "a.gguf", "mmproj-a.gguf", "mmproj-b.gguf")
    assert found.returncode == 1
    assert "more than one mmproj file in" in found.stderr
    assert "ARGS" not in found.stdout


@pytest.mark.parametrize(
    "parts",
    [
        ("mmproj-F16.gguf",),
        ("made-up-00002-of-00002.gguf",),
        ("made-up-00001-of-00002.gguf", "other-00001-of-00002.gguf"),
        ("made-up.gguf", "other.gguf"),
        ("made-up.safetensors",),
    ],
)
def test_a_folder_of_weights_without_one_first_part_is_refused(
    tmp_path: Path, parts: tuple[str, ...]
) -> None:
    found = started_from_folder(tmp_path, *parts)
    assert found.returncode == 1
    assert "no single first part of the weights in" in found.stderr
    assert "ARGS" not in found.stdout


def test_weights_that_do_not_match_the_entry_are_refused(tmp_path: Path) -> None:
    found = started(tmp_path, weights_hash="f" * 64)
    assert found.returncode == 1
    assert "the weights do not match the settings for local" in found.stderr
    assert "ARGS" not in found.stdout


def test_weights_of_a_model_with_no_known_sampling_are_refused(tmp_path: Path) -> None:
    found = started(tmp_path, weights="made-up-model.gguf")
    assert found.returncode == 2
    assert "no sampling is known for the weights made-up-model.gguf" in found.stderr


def test_each_model_s_kv_size_and_sampling_reach_mlx_lm(tmp_path: Path) -> None:
    for weights, kv_bytes, temp in (
        ("Qwen4-35B-A3B-4bit", 25_600, "1.0"),
        ("Qwen3.6-35B-A3B-4bit", 20_480, "0.6"),
        ("Qwen3.8-27B-4bit", 65_536, "1.0"),
        ("Qwen3-4B-4bit", 147_456, "0.6"),
    ):
        args, env = args_and_env(
            started(tmp_path, weights, server="mlx-lm 0.32.2", model="default_model")
        )
        assert args == (
            f"ARGS: --host 127.0.0.1 --port 9931 --model /made-up/{weights}"
            " --decode-concurrency 2 --prompt-concurrency 2"
            f" --prompt-cache-bytes {kv_bytes * 65_536 * 2}"
            " --allowed-origins http://127.0.0.1:9931"
            f" --temp {temp} --top-p 0.95 --top-k 20 --min-p 0"
        )
        assert "ANTHROPIC_API_KEY=made-up-key" not in env


def test_vllm_metal_starts_with_its_parsers_limits_and_reports_off(
    tmp_path: Path,
) -> None:
    found = started(tmp_path, server="vllm-metal 0.34.0")
    args, env = args_and_env(found)
    assert args == (
        "ARGS: serve /made-up/Qwen3.6-35B-A3B-Q4_K_M.gguf --host 127.0.0.1"
        " --port 9931 --served-model-name local --max-model-len 65536"
        " --max-num-seqs 2 --gpu-memory-utilization 0.55"
        " --enable-auto-tool-choice --tool-call-parser qwen3_coder"
        " --reasoning-parser qwen3 --enable-prompt-tokens-details"
        " --language-model-only"
        ' --override-generation-config {"temperature": 0.6, "top_p": 0.95,'
        ' "top_k": 20, "min_p": 0}'
    )
    assert "VLLM_NO_USAGE_STATS=1" in env
    assert "DO_NOT_TRACK=1" in env


@pytest.mark.parametrize("field", ["server", "server_dir", "base_url", "thinking_cap"])
def test_a_field_that_cannot_be_read_stops_the_script(
    tmp_path: Path, field: str
) -> None:
    found = started(tmp_path, unknown=field)
    assert found.returncode == 9
    assert "made-up uv was asked: " in found.stderr
    assert "ARGS" not in found.stdout


def test_a_home_with_signs_in_its_path_is_kept_as_it_is(tmp_path: Path) -> None:
    home = tmp_path / "a|b&c"
    home.mkdir()
    args, env = args_and_env(started(home))
    assert any(
        line == f"PATH={home}/home/lamplighter-models/server/bin:/usr/bin:/bin"
        for line in env
    )
    assert args.startswith("ARGS: --host 127.0.0.1 --port 9931 ")


def test_an_unknown_server_is_refused(tmp_path: Path) -> None:
    found = started(tmp_path, server="made-up-server 1")
    assert found.returncode == 2
    assert "unknown server: made-up-server" in found.stderr


def test_the_script_takes_exactly_three_arguments() -> None:
    found = subprocess.run(
        ["/bin/sh", str(SCRIPT), "made-up.toml"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert found.returncode == 2
    assert "usage:" in found.stderr
