"""The config record: built from the settings and your folder, its id, its refusals."""

from pathlib import Path
from typing import Any, cast

import pytest

from lamplighter.app.config import read_place
from lamplighter.app.config_record import (
    BEHAVIOUR_TABLES,
    config_from_record,
    config_record,
    refused_config,
)
from lamplighter.app.model_settings import (
    ModelEntry,
    ServerPlace,
    YourServer,
    with_server_place,
)
from lamplighter.core import DEFAULT_SUB_RUNS, SubRunSettings
from lamplighter.ports import Failure, JsonObject, config_record_id
from tests.config_kit import (
    SKILL,
    changed,
    loaded,
    made_up_record,
    settings_file,
    with_skill,
)
from tests.settings_text import GOOD, labelled, with_browser, with_local
from tests.test_model_settings import at_account, without_prices
from tests.test_own_files import write_skill, write_tool_description


def refusal(record: JsonObject) -> str:
    found = refused_config(record)
    assert isinstance(found, Failure), "the record was let through"
    assert found.kind == "invalid_input"
    return found.message


def reversed_keys(value: Any) -> Any:
    if isinstance(value, dict):
        items = cast(dict[str, Any], value).items()
        return {key: reversed_keys(item) for key, item in reversed(list(items))}
    if isinstance(value, list):
        return [reversed_keys(item) for item in cast(list[Any], value)]
    return value


def test_the_id_is_the_same_under_any_order_of_keys(tmp_path: Path) -> None:
    record = with_skill(made_up_record(tmp_path))
    assert list(reversed_keys(record)) != list(record)
    assert config_record_id(reversed_keys(record)) == config_record_id(record)


def test_one_character_more_gives_a_new_id(tmp_path: Path) -> None:
    record = made_up_record(tmp_path)
    system = cast(dict[str, Any], record["settings"])["run"]["system"]
    other = changed(record, "settings", "run", "system", to=system + ".")
    assert config_record_id(other) != config_record_id(record)


def test_the_record_holds_behaviour_and_your_texts(tmp_path: Path) -> None:
    own = tmp_path / "own"
    write_skill(own, "pdf-forms", references={"fields.md": "Made-up field list."})
    (own / "AGENTS.md").write_text("Answer in made-up units.\n")
    write_tool_description(own, "shell.md", "Run one made-up command.")
    record = config_record(loaded(tmp_path))
    assert refused_config(record) is None
    assert record["instructions"] == "Answer in made-up units.\n"
    assert record["skills"] == {
        "pdf-forms": {
            "files": {
                "SKILL.md": (own / "skills/pdf-forms/SKILL.md").read_text(),
                "references/fields.md": "Made-up field list.",
            }
        }
    }
    assert record["tool_descriptions"] == {"shell": "Run one made-up command."}
    settings = cast(dict[str, Any], record["settings"])
    assert sorted(settings) == [
        "context",
        "memory",
        "models",
        "policy",
        "routes",
        "run",
        "tools",
    ]
    assert "work_dir" not in settings["tools"]
    assert "scratch_dir" not in settings["tools"]
    assert "shell_path" not in settings["tools"]
    assert "own_dir" not in settings["context"]


def test_where_a_run_happens_is_not_in_the_id(tmp_path: Path) -> None:
    here = made_up_record(tmp_path / "here", with_local())
    moved = (
        with_local()
        .replace('work_dir = "~/made-up-work"', 'work_dir = "~/other-work"')
        .replace('scratch_dir = "~/made-up-scratch"', 'scratch_dir = "~/other-scratch"')
        .replace('shell_path = "/usr/bin:/bin"', 'shell_path = "/bin"')
        .replace("http://127.0.0.1:9931", "http://127.0.0.1:9932")
        .replace("~/lamplighter-models/llama", "~/lamplighter-models/other")
        .replace('dir = "~/.lamplighter"', 'dir = "~/.other-store"')
    )
    there = made_up_record(tmp_path / "there", moved)
    assert config_record_id(there) == config_record_id(here)
    local = cast(dict[str, Any], here["settings"])["models"][1]
    assert local["name"] == "local"
    assert "base_url" not in local and "server_dir" not in local
    assert local["weights_sha256"] == "0" * 64


def test_how_the_app_shows_a_model_is_not_in_the_id(tmp_path: Path) -> None:
    plain = made_up_record(tmp_path / "plain", with_local())
    text = labelled(labelled(with_local(), "local", "Made-up Local"), "frontier", "P")
    text = text.replace('name = "local"\n', 'name = "local"\nshown_as = "Mine"\n', 1)
    shown = made_up_record(tmp_path / "shown", text)
    assert config_record_id(shown) == config_record_id(plain)
    models = cast(dict[str, Any], shown["settings"])["models"]
    assert not any({"label", "shown_as"} & model.keys() for model in models)


def test_a_stored_config_gets_the_labels_of_the_models_on_this_mac_back(
    tmp_path: Path,
) -> None:
    text = labelled(with_local(), "local", "Made-up Local")
    record = made_up_record(tmp_path / "stored", text)
    renamed = settings_file(tmp_path / "now", labelled(with_local(), "local", "New"))
    config = config_from_record(record, read_place(renamed))
    assert {entry.name: entry.label for entry in config.models} == {
        "frontier": None,
        "local": "New",
    }


def test_a_model_you_run_yourself_gets_its_label_back_too(tmp_path: Path) -> None:
    profile = loaded(tmp_path, with_local()).models[1].profile
    server = YourServer("ollama", "")
    entry = ModelEntry("mine", profile, None, None, yours=server)
    place = ServerPlace("http://127.0.0.1:11434", "", label="Made-up 8B")
    assert with_server_place(entry, {"mine": place}).label == "Made-up 8B"


def test_a_thinking_cap_is_in_the_record_only_when_it_is_set(tmp_path: Path) -> None:
    markers = 'call_markers = ["<tool_call>", "<function="]'
    capped = with_local().replace(markers, f"{markers}\nthinking_cap = 8_192", 1)
    without = made_up_record(tmp_path / "without", with_local())
    with_cap = made_up_record(tmp_path / "with", capped)
    local = cast(dict[str, Any], without["settings"])["models"][1]
    assert "thinking_cap" not in local
    local = cast(dict[str, Any], with_cap["settings"])["models"][1]
    assert local["thinking_cap"] == 8192
    assert refused_config(with_cap) is None
    assert config_record_id(with_cap) != config_record_id(without)


def test_how_hard_a_model_can_think_is_in_the_record_only_when_it_is_known(
    tmp_path: Path,
) -> None:
    hints = "cache_hints = 4"
    levels = 'efforts = ["low", "high"]\nusual_effort = "low"'
    without = made_up_record(tmp_path / "without", GOOD)
    known = made_up_record(
        tmp_path / "with", GOOD.replace(hints, f"{hints}\n{levels}", 1)
    )
    (model,) = cast(dict[str, Any], without["settings"])["models"]
    assert "efforts" not in model and "usual_effort" not in model
    (model,) = cast(dict[str, Any], known["settings"])["models"]
    assert (model["efforts"], model["usual_effort"]) == (["low", "high"], "low")
    assert refused_config(without) is None and refused_config(known) is None
    assert config_record_id(known) != config_record_id(without)


@pytest.mark.parametrize("priced", [True, False])
def test_a_model_at_an_account_you_added_is_kept_with_how_it_is_called(
    tmp_path: Path, priced: bool
) -> None:
    text = at_account() if priced else without_prices(at_account())
    record = made_up_record(tmp_path, text)
    (model,) = cast(dict[str, Any], record["settings"])["models"]
    assert (model["adapter"], model["api"]) == ("deepseek", "chat_completions")
    assert ("prices" in model) == priced
    # Where the account is stays in the Keychain, beside its key.
    assert "address" not in model and "base_url" not in model
    assert refused_config(record) is None


def test_the_price_of_the_hour_is_in_the_record_only_when_it_is_set(
    tmp_path: Path,
) -> None:
    five_minutes = "cache_write = 5_000_000"
    hour = f"{five_minutes}\ncache_write_hour = 8_000_000"
    without = made_up_record(tmp_path / "without", GOOD)
    priced = made_up_record(tmp_path / "with", GOOD.replace(five_minutes, hour, 1))
    prices = cast(dict[str, Any], without["settings"])["models"][0]["prices"]
    assert "cache_write_hour" not in prices
    prices = cast(dict[str, Any], priced["settings"])["models"][0]["prices"]
    assert prices["cache_write_hour"] == 8_000_000
    # Both are read back, so a config stored before there was one still loads.
    assert refused_config(without) is None and refused_config(priced) is None
    assert config_record_id(priced) != config_record_id(without)


def test_seeing_images_is_in_the_record_only_when_it_is_not_the_usual(
    tmp_path: Path,
) -> None:
    plain = made_up_record(tmp_path / "plain", with_local())
    # Claude sees unless its entry says not, and a model on this Mac the
    # other way round.
    said = with_local().replace("cache_hints = 4\n", "cache_hints = 4\nimages = true\n")
    said = said.replace("cache_hints = 0\n", "cache_hints = 0\nimages = false\n")
    usual = made_up_record(tmp_path / "usual", said)
    assert config_record_id(usual) == config_record_id(plain)

    turned = said.replace("images = true", "images = made").replace("= false", "= true")
    other = made_up_record(tmp_path / "other", turned.replace("= made", "= false"))
    hosted, local = cast(dict[str, Any], other["settings"])["models"][:2]
    assert (hosted["images"], local["images"]) == (False, True)
    assert refused_config(other) is None
    assert config_record_id(other) != config_record_id(plain)


def test_a_rule_written_another_way_gives_the_same_id(tmp_path: Path) -> None:
    # No rules at all is the empty table, and the record says so.
    without = GOOD[: GOOD.index("[[policy.rules]]")]
    record = made_up_record(tmp_path / "none", without)
    policy = cast(dict[str, Any], record["settings"])["policy"]
    assert policy == {"approval_minutes": 30, "rules": []}


def test_the_record_is_read_back_as_the_settings_file_was(tmp_path: Path) -> None:
    record = made_up_record(tmp_path, with_local())
    assert refused_config(record) is None


@pytest.mark.parametrize(
    ("path", "to", "reason"),
    [
        (("extra",), 1, "it must have exactly the keys"),
        (("v",), 2, "v must be 1"),
        (("settings", "service"), {}, "settings must hold exactly"),
        (("instructions",), 3, "instructions must be a text or null"),
        (("settings", "run", "max_steps"), 40.0, "it has no canonical form"),
    ],
)
def test_a_record_of_the_wrong_shape_is_refused(
    tmp_path: Path, path: tuple[str, ...], to: Any, reason: str
) -> None:
    record = changed(made_up_record(tmp_path), *path, to=to)
    assert reason in refusal(record)


@pytest.mark.parametrize(
    ("path", "to", "reason"),
    [
        (("settings", "run", "max_steps"), 0, "run.max_steps must be at least 1"),
        (
            ("settings", "tools", "work_dir"),
            "/tmp",
            "work_dir says where a run happens",
        ),
        (("settings", "memory", "recall_max"), 99, "memory.recall_max must be from"),
        (
            ("settings", "context", "result_permille"),
            1,
            "context.result_permille must be from",
        ),
        (
            ("settings", "tools", "output_cap_chars"),
            1,
            "tools.output_cap_chars must be from",
        ),
    ],
)
def test_a_table_its_own_reader_refuses_is_refused(
    tmp_path: Path, path: tuple[str, ...], to: Any, reason: str
) -> None:
    record = changed(made_up_record(tmp_path), *path, to=to)
    assert reason in refusal(record)


def test_a_route_table_with_no_route_for_every_run_is_refused(tmp_path: Path) -> None:
    record = made_up_record(tmp_path, with_local())
    routes = cast(dict[str, Any], record["settings"])["routes"]
    assert [route["id"] for route in routes] == ["private", "default"]
    record = changed(record, "settings", "routes", to=routes[:1])
    assert 'the last route must have when = "always"' in refusal(record)


def test_a_policy_rule_with_an_id_of_a_fixed_case_is_refused(tmp_path: Path) -> None:
    record = made_up_record(tmp_path)
    rule = {"id": "protected_path", "decision": "allow", "action_class": "read"}
    record = changed(record, "settings", "policy", "rules", to=[rule])
    assert "id protected_path is kept for the harness's own rules" in refusal(record)


def test_a_local_entry_that_says_where_its_server_is_is_refused(
    tmp_path: Path,
) -> None:
    record = made_up_record(tmp_path, with_local())
    frontier, local = cast(dict[str, Any], record["settings"])["models"]
    models = [frontier, {**local, "base_url": "http://127.0.0.1:9931"}]
    record = changed(record, "settings", "models", to=models)
    assert "models[1].base_url says where a server is" in refusal(record)


@pytest.mark.parametrize("key", ["label", "shown_as"])
def test_an_entry_with_a_name_to_show_is_refused(tmp_path: Path, key: str) -> None:
    record = made_up_record(tmp_path)
    (frontier,) = cast(dict[str, Any], record["settings"])["models"]
    record = changed(record, "settings", "models", to=[{**frontier, key: "P"}])
    assert f"models[0].{key} says how the app shows a model" in refusal(record)


@pytest.mark.parametrize("text", [GOOD, without_prices(at_account())])
def test_a_hosted_model_named_by_a_moving_alias_is_refused(
    tmp_path: Path, text: str
) -> None:
    record = made_up_record(tmp_path, text)
    entry = cast(dict[str, Any], record["settings"])["models"][0]
    record = changed(
        record, "settings", "models", to=[{**entry, "model": "made-up-latest"}]
    )
    assert "an alias that moves" in refusal(record)


@pytest.mark.parametrize(
    ("files", "reason"),
    [
        ({"SKILL.md": SKILL.replace("name: read-first", "name: other")}, "header"),
        ({"notes.md": "Made-up notes."}, "has no SKILL.md"),
        ({"SKILL.md": SKILL, "../escape.md": "x"}, "has the file '../escape.md'"),
        ({"SKILL.md": SKILL, "/etc/x.md": "x"}, "has the file '/etc/x.md'"),
        ({"SKILL.md": SKILL, "scripts/run.sh": "x"}, "has the file 'scripts/run.sh'"),
        ({"SKILL.md": SKILL, "references/../x.md": "x"}, "references/../x.md"),
        (
            {"SKILL.md": "no header\n"},
            "SKILL.md does not start with a line that is ---",
        ),
    ],
)
def test_a_skill_that_breaks_the_skill_rules_is_refused(
    tmp_path: Path, files: dict[str, str], reason: str
) -> None:
    record = changed(
        made_up_record(tmp_path), "skills", to={"read-first": {"files": files}}
    )
    assert reason in refusal(record)


def test_a_skill_with_references_in_their_folder_is_kept(tmp_path: Path) -> None:
    files = {"SKILL.md": SKILL, "references/steps.md": "Made-up steps."}
    record = changed(
        made_up_record(tmp_path), "skills", to={"read-first": {"files": files}}
    )
    assert refused_config(record) is None


@pytest.mark.parametrize(
    ("name", "text", "reason"),
    [
        ("shell", "x" * 1_001, "is 1001 characters, over the most of 1000"),
        ("Read_File", "Made-up.", "'Read_File' is not a tool's name"),
        ("../shell", "Made-up.", "'../shell' is not a tool's name"),
    ],
)
def test_a_tool_description_too_long_or_of_no_tool_name_is_refused(
    tmp_path: Path, name: str, text: str, reason: str
) -> None:
    record = changed(made_up_record(tmp_path), "tool_descriptions", to={name: text})
    assert reason in refusal(record)


def test_a_description_of_a_tool_the_code_lacks_is_still_stored(
    tmp_path: Path,
) -> None:
    # Whether the tool exists is checked when a change is made, so a stored
    # config never turns into one that is refused after code drops a tool.
    record = changed(
        made_up_record(tmp_path), "tool_descriptions", to={"gone_tool": "Made-up."}
    )
    assert refused_config(record) is None


@pytest.mark.parametrize("character", ["\x07", "\r", "​", "‮", "﻿"])
def test_a_text_with_a_control_or_format_character_is_refused(
    tmp_path: Path, character: str
) -> None:
    record = changed(
        made_up_record(tmp_path), "instructions", to=f"Answer{character} plainly.\n"
    )
    assert f"U+{ord(character):04X}" in refusal(record)


def test_a_hidden_character_in_a_skill_is_refused_too(tmp_path: Path) -> None:
    record = with_skill(made_up_record(tmp_path), text=SKILL + "Then stop.​\n")
    assert "U+200B" in refusal(record)


def test_a_tab_and_a_newline_are_allowed(tmp_path: Path) -> None:
    record = changed(made_up_record(tmp_path), "instructions", to="A\tB\nC\n")
    assert refused_config(record) is None


def test_a_skill_too_long_to_load_whole_is_refused(tmp_path: Path) -> None:
    # One result holds at most tools.output_cap_chars of 30,000 characters.
    long = SKILL + "Read it.\n" * 4_000
    record = with_skill(made_up_record(tmp_path), text=long)
    assert "would be a tool result of" in refusal(record)


def test_windows_line_breaks_in_your_texts_round_trip(tmp_path: Path) -> None:
    own = tmp_path / "own"
    own.mkdir()
    (own / "AGENTS.md").write_bytes(b"One.\r\nTwo.\r\n")
    record = config_record(loaded(tmp_path))
    assert record["instructions"] == "One.\r\nTwo.\r\n"
    assert refused_config(record) is None


def test_a_carriage_return_alone_is_refused(tmp_path: Path) -> None:
    # Alone, it sends a terminal back to the line's start, over the text.
    record = changed(made_up_record(tmp_path), "instructions", to="Say yes.\rNo.\n")
    assert "U+000D" in refusal(record)


@pytest.mark.parametrize("text", ["﻿Answer.\n", "Answer.​\n"])
def test_your_folder_with_a_hidden_character_is_refused_when_read(
    tmp_path: Path, text: str
) -> None:
    # The reader and the record keep one rule, so a draft that is read
    # can always be stored.
    own = tmp_path / "own"
    own.mkdir()
    (own / "AGENTS.md").write_text(text, encoding="utf-8")
    with pytest.raises(ValueError, match="holds the character U\\+"):
        loaded(tmp_path)


def test_settings_with_a_hidden_character_are_refused_when_read(
    tmp_path: Path,
) -> None:
    text = GOOD.replace('system = "', 'system = "\\u202e', 1)
    assert text != GOOD
    with pytest.raises(ValueError, match="system holds the character U\\+202E"):
        loaded(tmp_path, text)


def test_instructions_over_their_limit_are_refused(tmp_path: Path) -> None:
    # 4,000 tokens at 2 bytes each is the made-up settings' most.
    record = made_up_record(tmp_path)
    assert refused_config(changed(record, "instructions", to="a" * 8_000)) is None
    too_long = changed(record, "instructions", to="a" * 8_001)
    assert "over context.max_instructions_tokens of 4000" in refusal(too_long)


def test_a_lone_surrogate_is_refused_and_not_raised(tmp_path: Path) -> None:
    record = changed(made_up_record(tmp_path), "instructions", to="Answer\ud800.\n")
    assert "no canonical form" in refusal(record)


@pytest.mark.parametrize(
    ("rule", "reason"),
    [
        ({"id": "x", "decision": "deny", "tool": "no_such_tool"}, "not a listed tool"),
        (
            {"id": "x", "decision": "allow", "tool": "shell", "action_class": "read"},
            "so the rule never matches",
        ),
    ],
)
def test_a_rule_a_run_would_refuse_at_its_start_is_refused(
    tmp_path: Path, rule: dict[str, str], reason: str
) -> None:
    record = changed(made_up_record(tmp_path), "settings", "policy", "rules", to=[rule])
    assert reason in refusal(record)


def test_a_rule_for_an_artifact_tool_is_taken(tmp_path: Path) -> None:
    rule = {"id": "x", "decision": "deny", "tool": "make_artifact"}
    record = changed(made_up_record(tmp_path), "settings", "policy", "rules", to=[rule])
    assert refused_config(record) is None


def test_a_rule_for_the_explorer_is_taken_even_when_no_sub_run_may_start(
    tmp_path: Path,
) -> None:
    rule = {"id": "x", "decision": "deny", "tool": "explore"}
    record = changed(made_up_record(tmp_path), "settings", "policy", "rules", to=[rule])
    assert refused_config(record) is None
    # The rule must still stand once they may start again.
    none = changed(record, "settings", "sub_runs", to={"offered": False})
    assert refused_config(none) is None


def test_a_tool_name_longer_than_a_file_of_tools_takes_is_refused(
    tmp_path: Path,
) -> None:
    long = "a" * 65
    record = changed(made_up_record(tmp_path), "tool_descriptions", to={long: "x"})
    assert f"{long!r} is not a tool's name" in refusal(record)
    fits = changed(made_up_record(tmp_path), "tool_descriptions", to={long[1:]: "x"})
    assert refused_config(fits) is None


@pytest.mark.parametrize(
    ("path", "to"),
    [
        (("settings", "policy"), {"approval_minutes": 30}),
        (
            ("settings", "policy", "rules"),
            [
                {
                    "id": "reads",
                    "decision": "allow",
                    "action_class": "read",
                    "tool": None,
                }
            ],
        ),
    ],
)
def test_a_table_in_another_form_than_the_record_writes_is_refused(
    tmp_path: Path, path: tuple[str, ...], to: Any
) -> None:
    # Each is read as the same behaviour as a form the record writes, and
    # would give it a second id.
    record = changed(made_up_record(tmp_path), *path, to=to)
    assert "is not in the form a record holds it" in refusal(record)


def test_a_record_with_no_browser_holds_no_browser_table(tmp_path: Path) -> None:
    # So a record made before there was a browser keeps its id.
    settings = cast(dict[str, Any], made_up_record(tmp_path)["settings"])
    assert frozenset(settings) == BEHAVIOUR_TABLES


def test_a_browser_is_in_the_record_without_where_its_programs_are(
    tmp_path: Path,
) -> None:
    record = made_up_record(tmp_path, with_browser())
    assert refused_config(record) is None
    browser = cast(dict[str, Any], record["settings"])["browser"]
    assert not {"docker", "node", "refused_networks"} & set(browser)
    assert browser["image"] == "made-up/browser@sha256:" + "a" * 64
    assert config_record_id(record) != config_record_id(made_up_record(tmp_path))
    moved = with_browser().replace("/usr/local/bin/docker", "/opt/bin/docker")
    there = made_up_record(tmp_path / "there", moved)
    assert config_record_id(there) == config_record_id(record)


@pytest.mark.parametrize(
    ("path", "to", "reason"),
    [
        (("settings", "browser", "docker"), "/bin/docker", "browser.docker says"),
        (("settings", "browser", "restarts"), 9, "browser.restarts must be"),
        (("settings", "browser", "result_cap_chars"), 30_000, "at most tools."),
        (("settings", "browser", "made_up"), 1, "made_up is not a setting"),
    ],
)
def test_a_browser_table_its_reader_refuses_is_refused(
    tmp_path: Path, path: tuple[str, ...], to: Any, reason: str
) -> None:
    capped = with_browser().replace(
        "output_cap_chars = 30_000", "output_cap_chars = 26_000"
    )
    record = changed(made_up_record(tmp_path, capped), *path, to=to)
    assert reason in refusal(record)


def test_a_browser_site_written_another_way_is_refused(tmp_path: Path) -> None:
    # A site with no `signed_in` reads as one that is not signed in, so it
    # would give the same behaviour a second id.
    record = made_up_record(tmp_path, with_browser())
    other = changed(
        record,
        "settings",
        "browser",
        "sites",
        "docs",
        to={"origins": ["https://docs.example.com"]},
    )
    assert "settings.browser is not in the form a record holds it" in refusal(other)


def test_the_default_sub_runs_are_left_out_and_others_are_kept(
    tmp_path: Path,
) -> None:
    default = made_up_record(tmp_path / "default")
    assert "sub_runs" not in cast(dict[str, Any], default["settings"])
    none = GOOD.replace("[sub_runs]\noffered = true\n", "[sub_runs]\noffered = false\n")
    record = made_up_record(tmp_path / "none", none)
    settings = cast(dict[str, Any], record["settings"])
    assert settings["sub_runs"] == {"offered": False}
    assert config_record_id(record) != config_record_id(default)
    place = read_place(settings_file(tmp_path / "none", none))
    assert config_from_record(record, place).sub_runs == SubRunSettings(offered=False)
    stored = config_from_record(default, read_place(settings_file(tmp_path / "d")))
    assert stored.sub_runs == DEFAULT_SUB_RUNS


def test_a_record_that_writes_the_default_sub_runs_is_refused(tmp_path: Path) -> None:
    record = changed(
        made_up_record(tmp_path), "settings", "sub_runs", to={"offered": True}
    )
    assert "settings.sub_runs holds the default" in refusal(record)


@pytest.mark.parametrize(
    ("table", "reason"),
    [
        ({"offered": 4}, "expected bool, got int"),
        ({"offered": False, "max_depth": 1}, "needs exactly the fields"),
    ],
)
def test_sub_runs_its_reader_refuses_are_refused(
    tmp_path: Path, table: JsonObject, reason: str
) -> None:
    record = changed(made_up_record(tmp_path), "settings", "sub_runs", to=table)
    assert reason in refusal(record)


def test_where_the_weights_come_from_is_not_in_the_id(tmp_path: Path) -> None:
    here = made_up_record(tmp_path / "here", with_local())
    folder = 'server_dir = "~/lamplighter-models/llama"\n'
    weights = (
        'weights_dir = "~/lamplighter-models/weights/made-up"\n'
        'weights_from = { repo = "made-up/made-up-GGUF", revision = "'
        + "c" * 40
        + '", files = ["m.gguf"] }\n'
    )
    there = made_up_record(
        tmp_path / "there", with_local().replace(folder, folder + weights, 1)
    )
    assert config_record_id(there) == config_record_id(here)
    local = cast(dict[str, Any], there["settings"])["models"][1]
    assert "weights_dir" not in local and "weights_from" not in local
