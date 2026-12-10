"""Each rule a task's files can show has a made-up task that breaks only that rule."""

import pytest

from lamplighter.bench import (
    GROUPS,
    PINNED_IMAGE,
    REQUIRED,
    TaskFile,
    TaskForm,
    task_faults,
)

NAME = "made-up-task"
GATE_FORM = TaskForm(None, 1500.0)
TASK_TOML = """\
schema_version = "1.4"
# The check runs in a second container, on a copy of this folder.
artifacts = ["/app"]

[task]
name = "lamplighter-bench/made-up-task"
description = "Change one value in a made-up settings file."

[metadata]
group = "files"
drawn_from = "a made-up rule"

[agent]
timeout_sec = 1500.0

[verifier]
timeout_sec = 300.0
environment_mode = "separate"

[environment]
build_timeout_sec = 600.0
cpus = 1
memory_mb = 1024
"""
DOCKERFILE = f"""\
FROM {PINNED_IMAGE}
WORKDIR /app
COPY files/ /app/
RUN mkdir -p -m 755 /opt/vendor
COPY --chmod=644 outside/LICENSE /opt/vendor/LICENSE
RUN /app/prepare.sh
"""
TEST_SH = """\
#!/bin/bash
if cmp -s /app/settings.ini /tests/expected.ini; then
  echo 1 > /logs/verifier/reward.txt
else
  echo 0 > /logs/verifier/reward.txt
fi
"""
GOOD = {
    "instruction.md": "Set port to 8080 in settings.ini. The docs are at https://docs.example.invalid/.\n",
    "task.toml": TASK_TOML,
    "environment/Dockerfile": DOCKERFILE,
    "environment/.dockerignore": ".DS_Store\n",
    "environment/files/settings.ini": "port = 80\n",
    "environment/files/prepare.sh": "#!/bin/bash\nmkdir -p /app/logs\n",
    # A task's own files may name an installer: a script that fails on purpose.
    "environment/files/download.sh": "#!/bin/bash\ncurl http://prices.example.invalid/list.csv\n",
    "environment/outside/LICENSE": "A made-up licence.\n",
    "solution/solve.sh": "#!/bin/bash\nsed -i 's/80/8080/' /app/settings.ini\n",
    "tests/test.sh": TEST_SH,
    "tests/expected.ini": "port = 8080\n",
}


def _files(texts: dict[str, str]) -> list[TaskFile]:
    return [
        TaskFile(path, text.encode(), executable=path.endswith(".sh"), link=False)
        for path, text in texts.items()
    ]


def _faults(name: str = NAME, **changed: str | None) -> tuple[str, ...]:
    texts = dict(GOOD)
    for key, text in changed.items():
        path = key.replace("__", "/").replace("_dot_", ".")
        if text is None:
            del texts[path]
        else:
            texts[path] = text
    return task_faults(name, _files(texts), GATE_FORM, GROUPS)


def test_a_task_that_keeps_every_rule_has_no_fault() -> None:
    assert _faults() == ()


@pytest.mark.parametrize("name", ["Made-Up", "made_up", "made-up-", "-made", ""])
def test_a_folder_name_that_is_not_lowercase_words_with_hyphens(name: str) -> None:
    faults = task_faults(name, _files(GOOD), GATE_FORM, GROUPS)
    assert len(faults) == 1
    assert "name" in faults[0]


@pytest.mark.parametrize("path", REQUIRED)
def test_a_task_without_one_of_its_files(path: str) -> None:
    texts = {p: t for p, t in GOOD.items() if p != path}
    assert task_faults(NAME, _files(texts), GATE_FORM, GROUPS) == (
        f"There is no {path}.",
    )


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ('name = "lamplighter-bench/made-up-task"', 'name = "lamplighter-bench/other"'),
        ('name = "lamplighter-bench/made-up-task"', 'name = "made-up-task"'),
        ('artifacts = ["/app"]', "artifacts = []"),
        ('artifacts = ["/app"]\n', ""),
        ('environment_mode = "separate"', 'environment_mode = "shared"'),
        ("timeout_sec = 1500.0", "timeout_sec = 1200.0"),
        ("memory_mb = 1024", 'memory_mb = 1024\nnetwork_mode = "bridge"'),
        ('schema_version = "1.4"', 'schema_version = "1.3"'),
        ("[environment]", "[extra]\nkey = 1\n\n[environment]"),
    ],
)
def test_a_task_toml_that_differs_from_the_fixed_form(old: str, new: str) -> None:
    faults = _faults(task_dot_toml=TASK_TOML.replace(old, new, 1))
    assert len(faults) == 1
    assert faults[0].startswith("task.toml differs")


CODE_METADATA = """group = "files"
drawn_from = "a made-up rule"
session = "code"
test_command = ["python", "-m", "unittest", "-q"]
protected = ["tests"]
"""
PLAIN_METADATA = 'group = "files"\ndrawn_from = "a made-up rule"\n'


def test_a_task_may_name_the_session_its_trial_runs_in() -> None:
    code = TASK_TOML.replace(PLAIN_METADATA, CODE_METADATA)
    review = TASK_TOML.replace(
        PLAIN_METADATA, PLAIN_METADATA + 'session = "review"\nhead_is_own = true\n'
    )
    assert _faults(task_dot_toml=code) == ()
    assert _faults(task_dot_toml=review) == ()


def test_a_session_that_is_wrong_is_a_fault() -> None:
    text = TASK_TOML.replace(
        PLAIN_METADATA, CODE_METADATA.replace('["tests"]', '["/tests"]')
    )
    assert _faults(task_dot_toml=text) == (
        "task.toml protects '/tests', which is not a path inside /app.",
    )


@pytest.mark.parametrize("extra", ['session_note = "made-up"\n', "timeout = 3\n"])
def test_a_key_the_session_does_not_have_is_a_fault(extra: str) -> None:
    text = TASK_TOML.replace(PLAIN_METADATA, CODE_METADATA + extra)
    faults = _faults(task_dot_toml=text)
    assert len(faults) == 1
    assert faults[0].startswith("task.toml differs")


def test_a_session_key_without_a_session_is_a_fault() -> None:
    text = TASK_TOML.replace(PLAIN_METADATA, PLAIN_METADATA + 'protected = ["t"]\n')
    faults = _faults(task_dot_toml=text)
    assert len(faults) == 1
    assert faults[0].startswith("task.toml differs")


HARD_FORM = TaskForm("hard", 3900.0)
TIER_TOML = TASK_TOML.replace(
    'drawn_from = "a made-up rule"\n',
    'drawn_from = "a made-up rule"\n'
    'difficulty = "hard"\n'
    "expert_time_estimate_min = 90\n",
).replace("timeout_sec = 1500.0", "timeout_sec = 3900.0")


def _tier_faults(text: str) -> tuple[str, ...]:
    return task_faults(NAME, _files({**GOOD, "task.toml": text}), HARD_FORM, GROUPS)


def test_a_tier_task_names_its_tier_and_minutes_with_its_timeout() -> None:
    assert _tier_faults(TIER_TOML) == ()


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ('difficulty = "hard"', 'difficulty = "easy"'),
        ('difficulty = "hard"\n', ""),
        ("timeout_sec = 3900.0", "timeout_sec = 1500.0"),
    ],
)
def test_a_tier_task_toml_that_differs_from_its_tiers_form(old: str, new: str) -> None:
    faults = _tier_faults(TIER_TOML.replace(old, new, 1))
    assert len(faults) == 1
    assert faults[0].startswith("task.toml differs")


@pytest.mark.parametrize("minutes", ["0", "-5", "true", '"90"', "90.0", None])
def test_a_tier_task_without_a_whole_number_of_minutes(minutes: str | None) -> None:
    line = "expert_time_estimate_min = 90\n"
    new = "" if minutes is None else f"expert_time_estimate_min = {minutes}\n"
    faults = _tier_faults(TIER_TOML.replace(line, new))
    assert len(faults) == 1
    assert "expert_time_estimate_min" in faults[0]


def test_a_tier_task_names_the_tier_of_its_set() -> None:
    easy = TaskForm("easy", 3900.0)
    faults = task_faults(NAME, _files({**GOOD, "task.toml": TIER_TOML}), easy, GROUPS)
    assert faults == ("task.toml differs from the fixed form in metadata.",)


def test_a_gate_task_names_no_tier() -> None:
    text = TIER_TOML.replace("timeout_sec = 3900.0", "timeout_sec = 1500.0")
    faults = task_faults(NAME, _files({**GOOD, "task.toml": text}), GATE_FORM, GROUPS)
    assert len(faults) == 1
    assert faults[0] == "task.toml differs from the fixed form in metadata."


@pytest.mark.parametrize(
    ("old", "new", "word"),
    [
        ('group = "files"', 'group = "misc"', "group"),
        (
            'description = "Change one value in a made-up settings file."',
            'description = ""',
            "description",
        ),
        ('drawn_from = "a made-up rule"\n', "", "drawn_from"),
        ("[task]", "[task", "not TOML"),
    ],
)
def test_a_task_toml_with_a_free_line_wrong(old: str, new: str, word: str) -> None:
    faults = _faults(task_dot_toml=TASK_TOML.replace(old, new, 1))
    assert len(faults) == 1
    assert word in faults[0]


def test_a_task_may_be_in_a_group_the_split_adds() -> None:
    texts = {
        **GOOD,
        "task.toml": TASK_TOML.replace('group = "files"', 'group = "made-up"'),
    }
    assert task_faults(NAME, _files(texts), GATE_FORM, GROUPS | {"made-up"}) == ()
    assert task_faults(NAME, _files(texts), GATE_FORM, GROUPS) == (
        "task.toml's group 'made-up' is not a group of the bench.",
    )


@pytest.mark.parametrize(
    ("old", "new"),
    [
        (f"FROM {PINNED_IMAGE}", "FROM python:3.13-slim-bookworm"),
        (f"FROM {PINNED_IMAGE}", "FROM debian:bookworm-slim"),
        ("WORKDIR /app", "WORKDIR /srv"),
        ("RUN /app/prepare.sh", "RUN /app/other.sh"),
        ("RUN /app/prepare.sh", "RUN /opt/vendor/prepare.sh"),
        ("RUN /app/prepare.sh", "RUN prepare.sh"),
        ("RUN /app/prepare.sh", "RUN /app/prepare.sh --fast"),
        ("RUN /app/prepare.sh", "RUN chmod +x /app/prepare.sh"),
        ("COPY --chmod=644 outside/", "ADD --chmod=644 outside/"),
        ("COPY --chmod=644 outside/", "COPY --chmod=644 --chown=1000 outside/"),
        ("COPY --chmod=644 outside/LICENSE", "COPY --chmod=644 tests/expected.ini"),
        ("COPY --chmod=644 outside/LICENSE", "COPY --chmod=644"),
        ("COPY --chmod=644 outside/", "COPY outside/"),
        ("WORKDIR /app", "WORKDIR /app\nENV MADE_UP=1"),
        ("RUN mkdir -p -m 755 /opt/vendor\n", ""),
        ("RUN mkdir -p -m 755 /opt/vendor", "RUN mkdir -p -m 755 /opt/other"),
    ],
)
def test_a_dockerfile_line_it_may_not_have(old: str, new: str) -> None:
    faults = _faults(environment__Dockerfile=DOCKERFILE.replace(old, new, 1))
    assert len(faults) == 1, faults
    assert "Dockerfile" in faults[0] or "COPY" in faults[0]


def test_a_run_of_a_single_file_copied_in_is_allowed() -> None:
    one = DOCKERFILE.replace("COPY files/ /app/", "COPY files/prepare.sh /app/")
    assert _faults(environment__Dockerfile=one) == ()
    named = one.replace("files/prepare.sh /app/", "files/prepare.sh /app/prepare.sh")
    assert _faults(environment__Dockerfile=named) == ()


def test_a_file_from_outside_may_go_in_a_folder_named_with_a_slash() -> None:
    slashed = DOCKERFILE.replace("/opt/vendor/LICENSE", "/opt/vendor/")
    assert _faults(environment__Dockerfile=slashed) == ()


@pytest.mark.parametrize(
    "made", ["mkdir -p -m 700 /opt/vendor", "mkdir -p /opt/vendor"]
)
def test_a_folder_made_in_another_way_is_a_line_it_may_not_have(made: str) -> None:
    other = DOCKERFILE.replace("mkdir -p -m 755 /opt/vendor", made)
    assert _faults(environment__Dockerfile=other) == (
        f"The Dockerfile has a line it may not have: RUN {made}",
        "A COPY of outside/LICENSE needs RUN mkdir -p -m 755 /opt/vendor before it.",
    )


def test_a_folder_made_after_the_copy_is_too_late() -> None:
    late = DOCKERFILE.replace("RUN mkdir -p -m 755 /opt/vendor\n", "").replace(
        "RUN /app/prepare.sh", "RUN mkdir -p -m 755 /opt/vendor\nRUN /app/prepare.sh"
    )
    faults = _faults(environment__Dockerfile=late)
    assert faults == (
        "A COPY of outside/LICENSE needs RUN mkdir -p -m 755 /opt/vendor before it.",
    )


def test_a_comment_and_a_blank_line_in_the_dockerfile_are_allowed() -> None:
    commented = DOCKERFILE.replace(
        "WORKDIR /app", "# Where the agent works.\n\nWORKDIR /app"
    )
    assert _faults(environment__Dockerfile=commented) == ()


@pytest.mark.parametrize("named", ["/solution/solve.sh", "/app/tests/expected.ini"])
def test_a_check_that_reads_what_the_agent_can_reach(named: str) -> None:
    faults = _faults(tests__test_dot_sh=TEST_SH.replace("/tests/expected.ini", named))
    assert len(faults) == 1
    assert "can reach" in faults[0]


def test_a_check_that_reads_a_copy_it_does_not_have() -> None:
    faults = _faults(tests__test_dot_sh=TEST_SH.replace("expected.ini", "gone.ini"))
    assert faults == ("tests/test.sh reads /tests/gone.ini, which is not in tests/.",)


@pytest.mark.parametrize("word", ["pip", "apt", "apt-get", "curl", "wget", "uv"])
def test_a_check_that_installs_something(word: str) -> None:
    faults = _faults(tests__test_dot_sh=f"{word} install made-up\n{TEST_SH}")
    assert faults == (f"tests/test.sh installs something: it names {word}.",)


def test_a_shell_file_of_the_check_that_installs_something() -> None:
    faults = _faults(tests__setup_dot_sh="#!/bin/bash\nwget made-up\n")
    assert faults == ("tests/setup.sh installs something: it names wget.",)


def test_a_dockerfile_that_installs_something() -> None:
    faults = _faults(environment__Dockerfile=f"{DOCKERFILE}# pip is not here\n")
    assert faults == ("environment/Dockerfile installs something: it names pip.",)


@pytest.mark.parametrize(
    "url",
    [
        "https://example.com/list",
        "http://prices.example.net",
        "https://invalid.example/",
    ],
)
def test_a_host_that_is_not_under_invalid(url: str) -> None:
    faults = _faults(environment__files__notes_dot_txt=f"See {url} for more.\n")
    assert len(faults) == 1
    assert "not under .invalid" in faults[0]


def test_an_instruction_that_names_app() -> None:
    faults = _faults(instruction_dot_md="Set port to 8080 in /app/settings.ini.\n")
    assert faults == (
        "instruction.md names /app: it names paths inside the work folder.",
    )


def test_a_dockerignore_that_is_not_the_one_line() -> None:
    faults = _faults(environment___dot_dockerignore=".DS_Store\n*.pyc\n")
    assert faults == ("environment/.dockerignore is not the one line .DS_Store.",)


@pytest.mark.parametrize(
    "target",
    [
        "/opt/reports/latest.txt",
        "../../../outside.txt",
        "a/../../../../x",
        "./../../../x",
    ],
)
def test_a_link_that_leads_out_of_the_task_folder(target: str) -> None:
    link = TaskFile("environment/files/latest.txt", target.encode(), False, True)
    faults = task_faults(NAME, [*_files(GOOD), link], GATE_FORM, GROUPS)
    assert faults == (
        "environment/files/latest.txt is a link that leads out of the task's folder.",
    )


@pytest.mark.parametrize("target", ["settings.ini", "../files/./settings.ini", "../.."])
def test_a_link_that_stays_in_the_task_folder_is_allowed(target: str) -> None:
    link = TaskFile("environment/files/latest.txt", target.encode(), False, True)
    assert task_faults(NAME, [*_files(GOOD), link], GATE_FORM, GROUPS) == ()


def test_a_file_whose_text_looks_like_a_path_out_is_not_a_link() -> None:
    plain = TaskFile(
        "environment/files/where.txt", b"/opt/reports/latest.txt", False, False
    )
    assert task_faults(NAME, [*_files(GOOD), plain], GATE_FORM, GROUPS) == ()


RULE = "Rule: settings.ini sets port to 8080."
CHECK_PY = f"""\
import sys
SET = {RULE!r}
if open("/app/settings.ini").read() != "port = 8080\\n":
    print(SET, file=sys.stderr)
    sys.exit(1)
"""


def _with_rules(check: str, rules: str) -> tuple[str, ...]:
    return _faults(tests__check_dot_py=check, tests__rules_dot_txt=rules)


def test_a_check_that_prints_the_rule_its_list_holds_has_no_fault() -> None:
    assert _with_rules(CHECK_PY, f"{RULE}\n") == ()


def test_a_rule_the_check_prints_that_its_list_does_not_hold() -> None:
    assert _with_rules(CHECK_PY, "") == (
        f"The check prints {RULE!r}, which tests/rules.txt does not list.",
    )


def test_a_rule_the_list_holds_that_the_check_never_prints() -> None:
    other = "Rule: settings.ini keeps its comments."
    assert _with_rules(CHECK_PY, f"{RULE}\n{other}\n") == (
        f"tests/rules.txt lists {other!r}, which the check never prints.",
    )


def test_a_line_of_the_list_that_is_not_a_rule() -> None:
    assert _with_rules(CHECK_PY, f"{RULE}\nsettings.ini sets the port\n") == (
        "tests/rules.txt has a line that is not a rule: 'settings.ini sets the port'.",
    )


def test_a_rule_in_any_python_file_of_the_check_counts() -> None:
    helper = f"MESSAGE = {RULE!r}\n"
    assert _faults(tests__words_dot_py=helper) == (
        f"The check prints {RULE!r}, which tests/rules.txt does not list.",
    )


def test_a_rule_line_built_from_values_is_refused() -> None:
    built = CHECK_PY.replace(
        f"SET = {RULE!r}", 'SET = f"Rule: {sys.argv[0]} sets port"'
    )
    assert _with_rules(built, "") == (
        "tests/check.py builds a rule line from values in an f-string.",
    )


@pytest.mark.parametrize(
    "message",
    [
        f"{RULE}\nThe port is 80.",
        f"{RULE} The port is 80.",
        f" {RULE}",
        f"The check says: {RULE}",
        "Rule: ",
    ],
)
def test_a_rule_line_that_is_not_one_whole_line_is_refused(message: str) -> None:
    check = CHECK_PY.replace(f"SET = {RULE!r}", f"SET = {message!r}")
    assert _with_rules(check, "") == (
        f"tests/check.py has a rule line that is not one whole line: {message!r}.",
    )


@pytest.mark.parametrize(
    "printed",
    [
        'f"{SET} It holds 80."',
        'SET + " It holds 80."',
        '"%s, port 80" % SET',
        f'{RULE!r} + " It holds 80."',
    ],
)
def test_a_rule_line_joined_to_other_text_is_refused(printed: str) -> None:
    check = CHECK_PY.replace("print(SET,", f"print({printed},")
    assert _with_rules(check, "") == (
        "tests/check.py prints a rule line with other text beside it.",
    )


CALLS = [
    "print(SET, 80,",
    "print(SET, end='',",
    "print(SET, sep=' ',",
]


@pytest.mark.parametrize("call", CALLS)
def test_a_rule_line_printed_with_more_is_refused(call: str) -> None:
    check = CHECK_PY.replace("print(SET,", call)
    assert _with_rules(check, "") == (
        "tests/check.py prints a rule line with other text beside it.",
    )


def test_a_check_that_is_not_python() -> None:
    assert _with_rules("if True\n", "") == ("tests/check.py is not Python.",)
