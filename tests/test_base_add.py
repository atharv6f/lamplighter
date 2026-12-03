"""Adding a base: the download and conversion, the token check, the hash and its facts.

The env's Python is made up: it makes a made-up base folder and reports a
made-up tokenizer that reads each character as its own token and each
answer as one token, unless a test changes that.
"""

import argparse
import io
import json
import tomllib
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import cast

import pytest

from lamplighter.app.base_add import BaseParts, BaseRequest, add_base, token_check
from lamplighter.app.code_revision import REPO_ROOT
from lamplighter.app.screen_commands import ScreenParts, screen_command
from lamplighter.app.weights_hash import weights_hash
from lamplighter.ports import Failure
from tests.fake_clock import FakeClock

REQUEST = BaseRequest("made-up-base", "made-up/tiny-base", "a" * 40)
# The bases the checked-in job file trains from, by the names it gives them.
JOB_BASES = tomllib.loads((REPO_ROOT / "bench" / "screen" / "job.toml").read_text())[
    "bases"
]
YES, NO = 1001, 1002
PROMPTS = ["Made-up prompt one. Answer:", "Answer:"]

type Report = dict[str, object]


def report_of(prompts: list[str]) -> Report:
    rows: list[dict[str, object]] = []
    for prompt in prompts:
        ids = [ord(character) for character in prompt]
        rows.append(
            {
                "prompt": ids,
                "masked": len(ids),
                "with_yes": [*ids, YES],
                "with_no": [*ids, NO],
                "rendered_yes": prompt + " yes",
                "rendered_no": prompt + " no",
            }
        )
    return {"yes": [YES], "no": [NO], "rows": rows}


def rows_of(report: Report) -> list[dict[str, object]]:
    rows = report["rows"]
    assert isinstance(rows, list)
    return cast(list[dict[str, object]], rows)


class MadeUpEnv:
    """Runs the screen's scripts as made-up ones, noting what each was given."""

    def __init__(self, change: Callable[[Report], None] = lambda _: None) -> None:
        self.change = change
        self.runs: list[tuple[str, list[str], dict[str, str]]] = []
        self.codes = {"screen_base.py": 0, "screen_tokens.py": 0}

    def __call__(
        self, python: Path, script: Path, words: list[str], env: Mapping[str, str]
    ) -> tuple[int, str]:
        self.runs.append((script.name, words, dict(env)))
        code = self.codes[script.name]
        if code != 0:
            return code, ""
        if script.name == "screen_base.py":
            base = Path(words[1])
            base.mkdir()
            (base / "config.json").write_text('{"made_up": true}')
            (base / "model.safetensors").write_text("made-up weights")
            return 0, "converting...\n" + json.dumps({"licence": "apache-2.0"}) + "\n"
        prompts = json.loads(Path(words[1]).read_text())
        report = report_of(prompts)
        self.change(report)
        return 0, json.dumps(report)


def made_up_parts(tmp_path: Path, env: MadeUpEnv) -> BaseParts:
    return BaseParts(
        home=tmp_path / "screen",
        scripts=Path("/made-up/checkout/models/screen"),
        user_home=str(tmp_path),
        run_python=env,
    )


def test_a_base_is_kept_under_its_hash_with_its_facts(tmp_path: Path) -> None:
    env = MadeUpEnv()
    parts = made_up_parts(tmp_path, env)
    found = add_base(REQUEST, parts)
    assert isinstance(found, str)
    kept = parts.home / "bases" / found
    assert weights_hash(kept) == found
    facts = json.loads((parts.home / "bases" / f"{found}.json").read_text())
    assert facts == {
        "name": "made-up-base",
        "repo": "made-up/tiny-base",
        "revision": "a" * 40,
        "licence": "apache-2.0",
        "yes_token_id": YES,
        "no_token_id": NO,
    }
    assert list((parts.home / "tmp").iterdir()) == []


@pytest.mark.parametrize("name", JOB_BASES)
def test_each_base_the_job_file_names_can_be_added_by_that_name(
    tmp_path: Path, name: str
) -> None:
    request = BaseRequest(name, REQUEST.repo, REQUEST.revision)
    found = add_base(request, made_up_parts(tmp_path, MadeUpEnv()))
    assert isinstance(found, str)


def test_only_the_download_reaches_the_network(tmp_path: Path) -> None:
    env = MadeUpEnv()
    parts = made_up_parts(tmp_path, env)
    add_base(REQUEST, parts)
    work = parts.home / "tmp" / "base-add"
    bin_path = f"{parts.home / 'env' / 'bin'}:/usr/bin:/bin"
    assert env.runs == [
        (
            "screen_base.py",
            [str(work / "download"), str(work / "base"), REQUEST.repo, "a" * 40],
            {
                "HOME": str(tmp_path),
                "PATH": bin_path,
                "HF_HUB_DISABLE_TELEMETRY": "1",
            },
        ),
        (
            "screen_tokens.py",
            [str(work / "base"), str(work / "prompts.json")],
            {
                "HOME": str(tmp_path),
                "PATH": bin_path,
                "HF_HUB_OFFLINE": "1",
                "TRANSFORMERS_OFFLINE": "1",
            },
        ),
    ]


def test_the_token_check_reads_twenty_of_the_screen_s_prompts(tmp_path: Path) -> None:
    seen: list[int] = []

    def count(report: Report) -> None:
        seen.append(len(rows_of(report)))

    add_base(REQUEST, made_up_parts(tmp_path, MadeUpEnv(count)))
    assert seen == [20]


@pytest.mark.parametrize(
    ("request_", "message"),
    [
        (BaseRequest("Made_Up", REQUEST.repo, REQUEST.revision), "is not 1 to 40"),
        (BaseRequest("m" * 41, REQUEST.repo, REQUEST.revision), "is not 1 to 40"),
        (BaseRequest("made..up", REQUEST.repo, REQUEST.revision), "is not 1 to 40"),
        (BaseRequest("made-up.", REQUEST.repo, REQUEST.revision), "is not 1 to 40"),
        (BaseRequest(REQUEST.name, "made-up", REQUEST.revision), "is not OWNER/NAME"),
        (BaseRequest(REQUEST.name, "a/b/c", REQUEST.revision), "is not OWNER/NAME"),
        (BaseRequest(REQUEST.name, REQUEST.repo, "main"), "40 hex digits"),
        (BaseRequest(REQUEST.name, REQUEST.repo, "A" * 40), "40 hex digits"),
    ],
)
def test_a_request_out_of_the_rules_runs_nothing(
    tmp_path: Path, request_: BaseRequest, message: str
) -> None:
    env = MadeUpEnv()
    failure = add_base(request_, made_up_parts(tmp_path, env))
    assert isinstance(failure, Failure)
    assert message in failure.message
    assert env.runs == []


@pytest.mark.parametrize("script", ["screen_base.py", "screen_tokens.py"])
def test_a_script_that_fails_keeps_no_base(tmp_path: Path, script: str) -> None:
    env = MadeUpEnv()
    env.codes[script] = 3
    parts = made_up_parts(tmp_path, env)
    failure = add_base(REQUEST, parts)
    assert isinstance(failure, Failure)
    assert "stopped with code 3" in failure.message
    assert not (parts.home / "bases").exists()


def test_a_base_that_fails_the_token_check_is_not_kept(tmp_path: Path) -> None:
    def merged(report: Report) -> None:
        # The last character of the prompt and " yes" read as one token.
        for row in rows_of(report):
            served = row["prompt"]
            assert isinstance(served, list)
            row["with_yes"] = [*cast(list[int], served)[:-1], 7]

    parts = made_up_parts(tmp_path, MadeUpEnv(merged))
    failure = add_base(REQUEST, parts)
    assert isinstance(failure, Failure)
    assert "Prompt 1 of the token check: training does not read it" in failure.message
    assert not (parts.home / "bases").exists()


def test_a_base_added_again_is_kept_as_it_is(tmp_path: Path) -> None:
    parts = made_up_parts(tmp_path, MadeUpEnv())
    first = add_base(REQUEST, parts)
    assert isinstance(first, str)
    facts = parts.home / "bases" / f"{first}.json"
    before = facts.read_text()
    assert add_base(REQUEST, parts) == first
    assert facts.read_text() == before


def test_a_second_name_for_a_kept_base_is_refused(tmp_path: Path) -> None:
    parts = made_up_parts(tmp_path, MadeUpEnv())
    first = add_base(REQUEST, parts)
    again = add_base(BaseRequest("made-up-again", REQUEST.repo, "b" * 40), parts)
    assert isinstance(again, Failure)
    assert again.message == "This base is kept already, as made-up-base."
    facts = json.loads((parts.home / "bases" / f"{first}.json").read_text())
    assert facts["name"] == "made-up-base"
    assert list((parts.home / "tmp").iterdir()) == []


def test_a_name_another_base_holds_is_refused_before_any_download(
    tmp_path: Path,
) -> None:
    env = MadeUpEnv()
    parts = made_up_parts(tmp_path, env)
    first = add_base(REQUEST, parts)
    assert isinstance(first, str)
    other = BaseRequest(REQUEST.name, "made-up/other-base", REQUEST.revision)
    refused = add_base(other, parts)
    assert isinstance(refused, Failure)
    assert refused.message == (
        f"The name made-up-base is the base {first[:12]}'s already."
    )
    assert len(env.runs) == 2


def test_a_tokenizer_report_that_is_not_json_is_named(tmp_path: Path) -> None:
    class Warns(MadeUpEnv):
        def __call__(
            self, python: Path, script: Path, words: list[str], env: Mapping[str, str]
        ) -> tuple[int, str]:
            code, said = super().__call__(python, script, words, env)
            if script.name == "screen_tokens.py":
                return code, "A made-up warning.\n" + said
            return code, said

    failure = add_base(REQUEST, made_up_parts(tmp_path, Warns()))
    assert isinstance(failure, Failure)
    assert failure.message == "The tokenizer's report is not JSON."


def test_a_folder_left_by_a_kill_is_removed_first(tmp_path: Path) -> None:
    parts = made_up_parts(tmp_path, MadeUpEnv())
    left = parts.home / "tmp" / "base-add" / "base"
    left.mkdir(parents=True)
    (left / "half-written").write_text("made up")
    assert isinstance(add_base(REQUEST, parts), str)


def test_the_check_gives_the_ids_of_the_two_answers() -> None:
    assert token_check(report_of(PROMPTS), PROMPTS) == (YES, NO)


def _changed(**changes: object) -> Report:
    return {**report_of(PROMPTS), **changes}


def _row_changed(**changes: object) -> Report:
    report = report_of(PROMPTS)
    rows_of(report)[1].update(changes)
    return report


@pytest.mark.parametrize(
    ("report", "message"),
    [
        (_changed(yes=[YES, 5]), "are not one token each"),
        (_changed(no=[]), "are not one token each"),
        (_changed(no=[YES]), "are not one token each"),
        (_changed(yes=[True]), "are not one token each"),
        (_changed(yes="1001"), "are not one token each"),
        (_changed(rows=report_of(PROMPTS[:1])["rows"]), "no row for each prompt"),
        (_changed(rows=None), "no row for each prompt"),
        (_row_changed(prompt=None), "Prompt 2 of the token check"),
        (_row_changed(with_no=[ord("A"), NO]), 'then " no" alone'),
        (
            _row_changed(rendered_yes="<user>Answer: yes"),
            'render the prompt and " yes"',
        ),
        (_row_changed(rendered_no="Answer:no"), 'render the prompt and " no"'),
        (_row_changed(masked=6), "would mask other than the prompt's tokens"),
        (_row_changed(masked=None), "would mask other than the prompt's tokens"),
        (None, "are not one token each"),
    ],
)
def test_the_check_refuses_answers_that_do_not_read_as_one_token(
    report: object, message: str
) -> None:
    failure = token_check(report, PROMPTS)
    assert isinstance(failure, Failure)
    assert message in failure.message


def test_the_command_prints_the_base_s_hash(tmp_path: Path) -> None:
    out, errors = io.StringIO(), io.StringIO()
    parts = ScreenParts(
        home=tmp_path / "screen",
        user_home=str(tmp_path),
        repo=Path("/made-up/checkout"),
        path="/usr/bin:/bin",
        run_uv=lambda arguments, environment: 0,
        run_python=MadeUpEnv(),
        open_survey=lambda: Failure("invalid_input", "none", "no survey here", "test"),
        open_mark=lambda: Failure("invalid_input", "none", "no mark here", "test"),
        open_dataset=lambda: Failure("invalid_input", "none", "no data here", "test"),
        open_fit=lambda: Failure("invalid_input", "none", "no fit here", "test"),
        open_test=lambda: Failure("invalid_input", "none", "no test here", "test"),
        read_screens=lambda: Failure("invalid_input", "none", "no store here", "test"),
        open_forget=lambda: Failure("invalid_input", "none", "no store here", "test"),
        read_adapters=lambda: Failure("invalid_input", "none", "no ledger here", "t"),
        sweep=lambda: None,
        clock=FakeClock(),
        out=out,
        errors=errors,
    )
    words = argparse.Namespace(
        action="base",
        step="add",
        name=REQUEST.name,
        repo=REQUEST.repo,
        revision=REQUEST.revision,
    )
    assert screen_command(words, parts) == 0
    found = out.getvalue().strip()
    assert (tmp_path / "screen" / "bases" / found).is_dir()
    assert errors.getvalue() == ""
