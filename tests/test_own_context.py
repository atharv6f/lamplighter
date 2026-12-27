"""Your own folder as the settings read it: kept, left out, or stopping all."""

import re
from pathlib import Path

import pytest

from lamplighter.adapters.builtin_tools import LoadableSkill, body_text
from lamplighter.app.config import Config, load_config
from lamplighter.app.main import tool_entries
from lamplighter.app.skill_header import (
    others_header_lines,
    skill_file_text,
    turned_off,
    with_outside_mark,
)
from lamplighter.core import harness_texts
from tests.settings_text import GOOD, with_local
from tests.test_own_files import write_skill, write_tool_description


def settings(tmp_path: Path, own: Path, *changes: tuple[str, str]) -> Path:
    text = GOOD.replace('own_dir = "~/made-up-own"', f'own_dir = "{own}"')
    for old, new in changes:
        assert old in text
        text = text.replace(old, new)
    path = tmp_path / "settings.toml"
    path.write_text(text)
    return path


def loaded(tmp_path: Path, *changes: tuple[str, str]) -> Config:
    return load_config(settings(tmp_path, tmp_path / "own", *changes))


def test_instructions_and_skills_are_read_and_their_files_hashed(
    tmp_path: Path,
) -> None:
    own = tmp_path / "own"
    write_skill(own, "pdf-forms", references={"fields.md": "Field list."})
    (own / "AGENTS.md").write_text("Answer in metric units.\n")
    config = loaded(tmp_path)
    assert config.own.instructions == "Answer in metric units.\n"
    assert [skill.name for skill in config.own.skills] == ["pdf-forms"]
    assert config.own.refused == ()
    assert [path for path, _ in config.own.files] == [
        "AGENTS.md",
        "skills/pdf-forms/SKILL.md",
        "skills/pdf-forms/references/fields.md",
    ]


def test_load_skill_is_listed_only_when_there_is_a_skill(tmp_path: Path) -> None:
    names = [entry.spec.name for entry in tool_entries(loaded(tmp_path))]
    assert "load_skill" not in names
    write_skill(tmp_path / "own", "pdf-forms")
    entries = {entry.spec.name: entry for entry in tool_entries(loaded(tmp_path))}
    assert entries["load_skill"].action_class == "read"
    skill = entries["load_skill"]
    assert (skill.taints, skill.outward, skill.outside) == (False, False, False)


def test_a_skill_with_words_written_after_outside_text_may_mark_a_chat(
    tmp_path: Path,
) -> None:
    file = write_skill(tmp_path / "own", "pdf-forms") / "SKILL.md"
    file.write_text(with_outside_mark(file.read_text()))
    entries = {entry.spec.name: entry for entry in tool_entries(loaded(tmp_path))}
    skill = entries["load_skill"]
    # Its text is still your own file's, so it is not wrapped as a page's is.
    assert (skill.taints, skill.outside) == (True, False)


def test_a_skill_over_its_share_of_the_room_is_left_out_with_its_line(
    tmp_path: Path,
) -> None:
    # A limit of 100,000 and a front of about 8,750 tokens leave a room of
    # about 91,250, and 50 permille of it is about 4,562 tokens: 9,120 bytes
    # at 2 bytes a token. The body is under the 30,000 characters of a result.
    own = tmp_path / "own"
    write_skill(own, "kept")
    write_skill(own, "long", body="x" * 12_000)
    config = loaded(tmp_path, ("result_permille = 250", "result_permille = 50"))
    assert [skill.name for skill in config.own.skills] == ["kept"]
    (line,) = config.own.refused
    assert line.startswith("The skill in skills/long is left out: its body would be")
    assert "over the 45" in line and "context.result_permille" in line
    assert all("long" not in path for path, _ in config.own.files)


def test_a_skill_that_fits_only_without_the_repeat_warning_is_left_out(
    tmp_path: Path,
) -> None:
    # The share is read from the line of a skill far over it. A loaded body
    # may end in the repeat warning, so a body whose result is exactly the
    # share without the warning is over it, and one shorter by the warning
    # is kept. At 2 bytes a token the share is twice its tokens in bytes.
    fifty = ("result_permille = 250", "result_permille = 50")
    write_skill(tmp_path / "over" / "own", "long", body="x" * 12_000)
    (line,) = loaded(tmp_path / "over", fifty).own.refused
    found = re.search(r"over the (\d+) that", line)
    assert found is not None
    most = int(found.group(1))
    wrapper = len(body_text(LoadableSkill("long", "", ())).encode("utf-8"))
    warning = len(("\n\n" + harness_texts.REPEAT_WARNING).encode("utf-8"))
    write_skill(tmp_path / "exact" / "own", "long", body="x" * (2 * most - wrapper))
    exact = loaded(tmp_path / "exact", fifty).own
    assert exact.skills == ()
    assert f"over the {most} that" in exact.refused[0]
    kept_body = "x" * (2 * most - wrapper - warning)
    write_skill(tmp_path / "kept" / "own", "long", body=kept_body)
    assert [skill.name for skill in loaded(tmp_path / "kept", fifty).own.skills] == [
        "long"
    ]


def test_a_skill_must_fit_the_share_of_the_smallest_room_of_any_ladder(
    tmp_path: Path,
) -> None:
    # The local model's limit is 64,536 and the frontier model's 99,000.
    # At 50 permille a body of 8,000 bytes, about 4,000 tokens, is under
    # the frontier model's share of about 4,500 and over the local one's of
    # about 2,800. The tools' own texts take a part, so neither is exact.
    write_skill(tmp_path / "own", "long", body="x" * 8_000)
    fifty = ("result_permille = 250", "result_permille = 50")
    assert [skill.name for skill in loaded(tmp_path, fifty).own.skills] == ["long"]
    text = with_local(GOOD).replace(
        'own_dir = "~/made-up-own"', f'own_dir = "{tmp_path / "own"}"'
    )
    path = tmp_path / "both.toml"
    path.write_text(text.replace(*fifty))
    both = load_config(path).own
    assert both.skills == ()
    share = re.search(r"over the (\d+) that context.result_perm", both.refused[0])
    assert share is not None
    assert 2_700 < int(share[1]) < 3_000


def test_a_reference_over_the_characters_of_a_result_is_left_out(
    tmp_path: Path,
) -> None:
    own = tmp_path / "own"
    write_skill(own, "kept")
    write_skill(own, "wide", references={"big.md": "y" * 30_000})
    config = loaded(tmp_path)
    assert [skill.name for skill in config.own.skills] == ["kept"]
    (line,) = config.own.refused
    assert "its reference big.md would be a tool result of 30" in line
    assert "over tools.output_cap_chars of 30000" in line


def test_a_front_over_half_of_the_limit_stops_everything(tmp_path: Path) -> None:
    # 8,000 bytes of instructions are 4,000 tokens, and the front of about
    # 12,500 is over half of a limit of 22,000. With 4,000 bytes the front is
    # about 10,500, under the half of 11,000.
    own = tmp_path / "own"
    own.mkdir()
    (own / "AGENTS.md").write_text("a" * 8_000)
    smaller = ("max_prompt_tokens = 100_000", "max_prompt_tokens = 22_000")
    with pytest.raises(
        ValueError,
        match="^frontier can take 22000 tokens at once, and",
    ):
        loaded(tmp_path, smaller)
    (own / "AGENTS.md").write_text("a" * 4_000)
    assert loaded(tmp_path, smaller).own.instructions == "a" * 4_000


def test_a_skills_index_over_its_cap_stops_everything(tmp_path: Path) -> None:
    write_skill(tmp_path / "own", "pdf-forms")
    capped = ("max_skills_index_tokens = 2_000", "max_skills_index_tokens = 10")
    with pytest.raises(ValueError, match="skills index is about .* tokens, over"):
        loaded(tmp_path, capped)


def test_a_result_share_under_a_thousand_tokens_stops_everything(
    tmp_path: Path,
) -> None:
    # A front of 4,000 to 6,000 leaves a room of under 20,000, and 50 permille
    # of that is under 1,000 tokens.
    with pytest.raises(ValueError, match=r"one result \d{3} tokens .* under the least"):
        loaded(
            tmp_path,
            ("max_prompt_tokens = 100_000", "max_prompt_tokens = 24_000"),
            ("result_permille = 250", "result_permille = 50"),
        )


def test_an_own_folder_that_is_a_link_stops_everything(tmp_path: Path) -> None:
    (tmp_path / "real").mkdir()
    (tmp_path / "own").symlink_to(tmp_path / "real")
    with pytest.raises(ValueError, match="^context.own_dir .* symbolic link"):
        loaded(tmp_path)


def test_a_description_of_a_listed_tool_is_kept_and_of_no_tool_left_out(
    tmp_path: Path,
) -> None:
    own = tmp_path / "own"
    write_tool_description(own, "shell.md", "Run one made-up command.")
    write_tool_description(own, "load_skill.md", "Load a made-up skill.")
    config = loaded(tmp_path)
    assert config.own.tool_descriptions == (("shell", "Run one made-up command."),)
    assert [path for path, _ in config.own.files] == ["tools/shell.md"]
    # load_skill is listed only when there is a skill, and there is none.
    assert config.own.refused == (
        "The tool description in tools/load_skill.md is left out: a run lists"
        " no tool named load_skill.",
    )


def test_a_description_of_the_explorer_is_kept_unless_no_sub_run_may_start(
    tmp_path: Path,
) -> None:
    write_tool_description(tmp_path / "own", "explore.md", "Look around for me.")
    config = loaded(tmp_path)
    assert config.own.tool_descriptions == (("explore", "Look around for me."),)
    none = loaded(tmp_path, ("offered = true", "offered = false"))
    assert none.own.tool_descriptions == ()
    assert none.own.refused == (
        "The tool description in tools/explore.md is left out: a run lists"
        " no tool named explore.",
    )


def test_the_front_is_counted_with_the_explorer_when_it_is_offered(
    tmp_path: Path,
) -> None:
    # The least limit, under two fronts either way: each refusal gives what
    # the front needs.
    own = tmp_path / "own"
    own.mkdir()
    (own / "AGENTS.md").write_text("a" * 6_000)
    smallest = ("max_prompt_tokens = 100_000", "max_prompt_tokens = 12_000")
    estimates: list[int] = []
    for offer in ("true", "false"):
        with pytest.raises(ValueError, match="Lamplighter needs") as raised:
            loaded(tmp_path, smallest, ("offered = true", f"offered = {offer}"))
        found = re.search(r"Lamplighter needs (\d+)", str(raised.value))
        assert found is not None
        estimates.append(int(found.group(1)))
    offered, not_offered = estimates
    assert offered > not_offered


def test_a_load_skill_description_goes_when_every_skill_is_left_out(
    tmp_path: Path,
) -> None:
    own = tmp_path / "own"
    write_skill(own, "too-long", body="Read it.\n" * 4_000)
    write_tool_description(own, "load_skill.md", "Load a made-up skill.")
    config = loaded(tmp_path)
    assert config.own.skills == ()
    assert config.own.tool_descriptions == ()
    assert config.own.files == ()
    assert config.own.refused[-1] == (
        "The tool description in tools/load_skill.md is left out: a run lists"
        " no tool named load_skill."
    )


def test_the_front_is_counted_with_the_descriptions_in_place(tmp_path: Path) -> None:
    # As above, a front of about 10,500 tokens fits a limit of 22,000. Five
    # descriptions of 1,000 characters each add about 1,700 tokens over the
    # code's own, and the front of about 12,200 no longer fits half of it.
    own = tmp_path / "own"
    own.mkdir()
    (own / "AGENTS.md").write_text("a" * 4_000)
    smaller = ("max_prompt_tokens = 100_000", "max_prompt_tokens = 22_000")
    assert loaded(tmp_path, smaller).own.instructions == "a" * 4_000
    for tool in ("shell", "read_file", "write_file", "edit_file", "web_fetch"):
        write_tool_description(own, f"{tool}.md", "b" * 1_000)
    with pytest.raises(
        ValueError,
        match="^frontier can take 22000 tokens at once, and",
    ):
        loaded(tmp_path, smaller)


def test_a_skill_turned_off_is_read_and_no_run_is_told_of_it(tmp_path: Path) -> None:
    file = write_skill(tmp_path / "own", "pdf-forms") / "SKILL.md"
    file.write_text(turned_off(file.read_text()))
    config = loaded(tmp_path)
    assert [skill.name for skill in config.own.skills] == ["pdf-forms"]
    assert config.own.index() == () and config.own.loadable() == ()
    assert "load_skill" not in [entry.spec.name for entry in tool_entries(config)]


def test_a_skill_someone_else_wrote_is_served_as_theirs(tmp_path: Path) -> None:
    file = write_skill(tmp_path / "own", "pdf-forms") / "SKILL.md"
    lines = others_header_lines("made-up.example", None)
    file.write_text(skill_file_text("pdf-forms", "Made up.", "Words.\n", lines))
    (skill,) = loaded(tmp_path).own.loadable()
    assert skill.by_others and skill.outside
