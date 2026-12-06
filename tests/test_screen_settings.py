"""The `[screen]` table: its loader, its checks, and how a stored config holds it."""

import dataclasses
from pathlib import Path
from typing import Any, cast

import pytest

from lamplighter.app.config import read_place
from lamplighter.app.config_record import config_from_record, refused_config
from lamplighter.core import CLAIMS_REF, DEFAULT_SCREEN, FIXED_TEXTS, ScreenSettings
from lamplighter.core.config_id import config_id
from lamplighter.ports import Failure, JsonObject, config_record_id
from tests.config_kit import changed, loaded, made_up_record, settings_file
from tests.settings_text import GOOD, with_local

ON = """
[screen]
enabled = true
server = "mlx-lm 0.32.2"
server_dir = "~/lamplighter-models/screen/env"
weights_sha256 = "1111111111111111111111111111111111111111111111111111111111111111"
adapter_sha256 = "2222222222222222222222222222222222222222222222222222222222222222"
yes_token_id = 9454
threshold_ppm = 250_000
concurrency = 4
max_ms = 20_000
"""
SCREEN_ON = ScreenSettings(
    enabled=True,
    server="mlx-lm 0.32.2",
    server_dir="~/lamplighter-models/screen/env",
    weights_sha256="1" * 64,
    adapter_sha256="2" * 64,
    yes_token_id=9454,
    threshold_ppm=250_000,
    concurrency=4,
    max_ms=20_000,
)


def with_screen(table: str = ON, base: str = GOOD) -> str:
    return base + table


def refused_load(tmp_path: Path, text: str) -> str:
    with pytest.raises(ValueError) as raised:
        loaded(tmp_path, text)
    return str(raised.value)


def test_a_file_with_no_screen_table_reads_as_off(tmp_path: Path) -> None:
    assert loaded(tmp_path).screen == DEFAULT_SCREEN
    assert DEFAULT_SCREEN.enabled is False


def test_a_whole_table_is_read(tmp_path: Path) -> None:
    assert loaded(tmp_path, with_screen()).screen == SCREEN_ON


def test_a_missing_field_takes_its_default(tmp_path: Path) -> None:
    table = ON.replace("max_ms = 20_000\n", "")
    assert loaded(tmp_path, with_screen(table)).screen.max_ms == 20_000


@pytest.mark.parametrize(
    ("old", "new", "named"),
    [
        ("max_ms = 20_000", "max_ms = 20_000\nwindows = 3", "screen.windows"),
        ("concurrency = 4", "concurrency = true", "screen.concurrency"),
        ("concurrency = 4", 'concurrency = "4"', "screen.concurrency"),
        ("concurrency = 4", "concurrency = 9", "screen.concurrency"),
        ("concurrency = 4", "concurrency = 0", "screen.concurrency"),
        ("max_ms = 20_000", "max_ms = 999", "screen.max_ms"),
        ("max_ms = 20_000", "max_ms = 120_001", "screen.max_ms"),
        ("threshold_ppm = 250_000", "threshold_ppm = 0", "screen.threshold_ppm"),
        ("yes_token_id = 9454", "yes_token_id = -1", "screen.yes_token_id"),
        ('"mlx-lm 0.32.2"', '"mlx-lm 0.32.3"', "screen.server"),
        ('adapter_sha256 = "2222', 'adapter_sha256 = "222G', "screen.adapter_sha256"),
        ("~/lamplighter-models/screen/env", "~/elsewhere/env", "screen.server_dir"),
        (
            "~/lamplighter-models/screen/env",
            "~/lamplighter-models/screen/../x",
            "screen.server_dir",
        ),
        (
            "~/lamplighter-models/screen/env",
            "~/lamplighter-models/screen/",
            "screen.server_dir",
        ),
    ],
)
def test_a_field_out_of_its_rules_is_refused_by_name(
    tmp_path: Path, old: str, new: str, named: str
) -> None:
    assert old in ON
    assert named in refused_load(tmp_path, with_screen(ON.replace(old, new)))


@pytest.mark.parametrize(
    ("field", "placeholder"),
    [
        ("weights_sha256", '"' + "0" * 64 + '"'),
        ("adapter_sha256", '"' + "0" * 64 + '"'),
        ("threshold_ppm", "1_000_000"),
    ],
)
def test_the_placeholders_are_refused_while_the_screen_is_on(
    tmp_path: Path, field: str, placeholder: str
) -> None:
    lines = [
        f"{field} = {placeholder}" if line.startswith(f"{field} =") else line
        for line in ON.splitlines()
    ]
    table = "\n".join(lines) + "\n"
    assert f"screen.{field}" in refused_load(tmp_path, with_screen(table))
    # Off, the same values are only placeholders.
    off = table.replace("enabled = true", "enabled = false")
    assert loaded(tmp_path / "off", with_screen(off)).screen.enabled is False


@pytest.mark.parametrize("port", [9941, 9942, 9943, 9944, 9945])
def test_a_local_model_on_a_screen_port_is_refused(tmp_path: Path, port: int) -> None:
    text = with_local().replace("127.0.0.1:9931", f"127.0.0.1:{port}")
    assert f"uses port {port}" in refused_load(tmp_path, text)
    with pytest.raises(ValueError, match=f"uses port {port}"):
        read_place(settings_file(tmp_path / "place", text))


def test_a_local_model_beside_the_screen_ports_is_read(tmp_path: Path) -> None:
    for port in (9940, 9946):
        text = with_local().replace("127.0.0.1:9931", f"127.0.0.1:{port}")
        loaded(tmp_path / str(port), text)


def test_the_place_reads_only_the_folder_of_a_screen_draft(tmp_path: Path) -> None:
    # A draft whose behaviour does not load stops no run of a stored config.
    draft = ON.replace("concurrency = 4", "concurrency = 99").replace(
        "screen/env", "screen/env-2"
    )
    place = read_place(settings_file(tmp_path, with_screen(draft)))
    assert place.screen_server_dir == "~/lamplighter-models/screen/env-2"
    moved = ON.replace("~/lamplighter-models/screen/env", "/tmp/env")
    with pytest.raises(ValueError, match="screen.server_dir"):
        read_place(settings_file(tmp_path / "moved", with_screen(moved)))


def test_a_record_leaves_out_the_screen_when_it_is_off(tmp_path: Path) -> None:
    record = made_up_record(tmp_path)
    assert "screen" not in cast(dict[str, Any], record["settings"])


def test_a_record_holds_the_screen_without_its_folder(tmp_path: Path) -> None:
    record = made_up_record(tmp_path / "on", with_screen())
    held = cast(dict[str, Any], record["settings"])["screen"]
    expected = dataclasses.asdict(SCREEN_ON)
    del expected["server_dir"]
    assert held == expected
    other = ON.replace("threshold_ppm = 250_000", "threshold_ppm = 250_001")
    moved = made_up_record(tmp_path / "other", with_screen(other))
    assert config_record_id(moved) != config_record_id(record)
    off = made_up_record(tmp_path / "off")
    assert config_record_id(off) != config_record_id(record)


def test_only_the_folder_changing_keeps_the_record_s_id(tmp_path: Path) -> None:
    record = made_up_record(tmp_path / "a", with_screen())
    moved = ON.replace("screen/env", "screen/env-2")
    again = made_up_record(tmp_path / "b", with_screen(moved))
    assert config_record_id(again) == config_record_id(record)


def test_a_stored_screen_runs_from_the_place_s_folder(tmp_path: Path) -> None:
    record = made_up_record(tmp_path / "on", with_screen())
    moved = ON.replace("screen/env", "screen/env-2")
    place = read_place(settings_file(tmp_path / "here", with_screen(moved)))
    config = config_from_record(record, place)
    assert config.screen == dataclasses.replace(
        SCREEN_ON, server_dir="~/lamplighter-models/screen/env-2"
    )


def test_a_record_without_the_table_runs_with_the_screen_off(tmp_path: Path) -> None:
    record = made_up_record(tmp_path / "off")
    place = read_place(settings_file(tmp_path / "here", with_screen()))
    assert config_from_record(record, place).screen.enabled is False


def refusal(record: JsonObject) -> str:
    found = refused_config(record)
    assert isinstance(found, Failure), "the record was let through"
    return found.message


def test_a_record_that_writes_the_default_screen_is_refused(tmp_path: Path) -> None:
    default = dataclasses.asdict(DEFAULT_SCREEN)
    del default["server_dir"]
    record = changed(made_up_record(tmp_path), "settings", "screen", to=default)
    assert "settings.screen holds the default" in refusal(record)


def test_a_record_whose_screen_names_a_folder_is_refused(tmp_path: Path) -> None:
    record = made_up_record(tmp_path, with_screen())
    table = dict(cast(dict[str, Any], record["settings"])["screen"])
    table["server_dir"] = "~/lamplighter-models/screen/env"
    moved = changed(record, "settings", "screen", to=table)
    assert "server_dir says where a run happens" in refusal(moved)


def test_a_record_whose_screen_breaks_a_rule_is_refused(tmp_path: Path) -> None:
    record = made_up_record(tmp_path, with_screen())
    table = dict(cast(dict[str, Any], record["settings"])["screen"])
    table["threshold_ppm"] = 1_000_000
    assert "screen.threshold_ppm" in refusal(
        changed(record, "settings", "screen", to=table)
    )


def test_the_config_id_is_unchanged_while_the_screen_is_off(tmp_path: Path) -> None:
    config = loaded(tmp_path)

    def made(screen: ScreenSettings | None) -> str:
        more = {} if screen is None else {"screen": screen}
        return config_id(
            config.models,
            config.routes,
            config.run,
            (),
            {},
            {},
            False,
            config.context,
            (),
            config.policy,
            config.memory,
            config.sub_runs,
            (),
            None,
            (),
            (),
            CLAIMS_REF,
            0,
            FIXED_TEXTS,
            **more,
        )

    before = made(None)
    assert made(DEFAULT_SCREEN) == before
    assert made(SCREEN_ON) != before
    moved = dataclasses.replace(SCREEN_ON, adapter_sha256="3" * 64)
    assert made(moved) != made(SCREEN_ON)
