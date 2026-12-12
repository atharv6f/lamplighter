"""The ports a wall with loopback keeps shut: from the settings and from lsof."""

import dataclasses
import socket
import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest

from lamplighter.app import shut_ports as shut_ports_module
from lamplighter.app.config import Config, load_config
from lamplighter.app.shut_ports import (
    listening_now,
    listening_ports_of,
    ports_named,
    shut_ports,
)
from lamplighter.core import SCREEN_PORTS

SETTINGS = Path(__file__).parents[1] / "lamplighter.toml"


def with_phoenix(url: str) -> Config:
    config = load_config(SETTINGS)
    return dataclasses.replace(
        config, traces=dataclasses.replace(config.traces, phoenix_url=url)
    )


def test_the_settings_name_the_traces_store_s_port_and_each_local_model_s() -> None:
    # The checked-in settings: Phoenix on 6006 and the local model on 9931.
    assert ports_named(load_config(SETTINGS), None) == {6006, 9931, *SCREEN_PORTS}


@pytest.mark.parametrize(
    ("url", "port"),
    [
        ("http://localhost:7000", 7000),
        ("http://[::1]:7001", 7001),
        ("http://127.0.0.2:7002", 7002),
        ("http://127.0.0.1", 80),
        ("https://localhost/", 443),
    ],
)
def test_an_address_of_this_mac_names_its_port_or_its_scheme_s(
    url: str, port: int
) -> None:
    assert port in ports_named(with_phoenix(url), None)


def test_your_trace_port_is_shut_beside_the_settings_file_s() -> None:
    assert {6006, 7007} <= ports_named(load_config(SETTINGS), 7007)


def test_an_address_elsewhere_names_no_port() -> None:
    assert ports_named(with_phoenix("https://traces.example:7003"), None) == {
        9931,
        *SCREEN_PORTS,
    }


def test_the_screen_s_ports_are_shut_while_it_is_off() -> None:
    config = load_config(SETTINGS)
    assert not config.screen.enabled
    assert set(SCREEN_PORTS) <= ports_named(config, None)


LSOF_FIELDS = (
    b"p501\nf7\nn127.0.0.1:6006\nf8\nn*:4317\n"
    b"p502\nf3\nn[::1]:9931\nf4\nn[fe80::1%lo0]:5353\n"
)


def test_each_name_line_of_lsof_gives_its_port() -> None:
    assert listening_ports_of(LSOF_FIELDS) == {6006, 4317, 9931, 5353}


def test_the_ports_shut_are_the_named_and_the_listening_sorted() -> None:
    config = load_config(SETTINGS)
    assert shut_ports(config, None, lambda: frozenset({4317, 5000})) == tuple(
        sorted({4317, 5000, 6006, 9931, *SCREEN_PORTS})
    )


def test_ports_that_cannot_be_read_give_no_loopback() -> None:
    assert shut_ports(load_config(SETTINGS), None, lambda: None) is None


def lsof_that(
    code: int, prints: bytes
) -> Callable[..., subprocess.CompletedProcess[bytes]]:
    """A made-up lsof run that prints `prints` and ends with `code`."""

    def run(argv: list[str], **options: object) -> subprocess.CompletedProcess[bytes]:
        del options
        assert argv[0] == "/usr/sbin/lsof"
        return subprocess.CompletedProcess(argv, code, prints, b"")

    return run


@pytest.mark.parametrize(
    ("code", "prints", "ports"),
    [
        (0, b"p1\nf2\nn*:7004\n", frozenset({7004})),
        (1, b"", frozenset[int]()),
        (1, b"p1\nf2\nn*:7004\n", None),
        (2, b"", None),
    ],
    ids=["listed", "none_listening", "said_one_and_printed", "failed"],
)
def test_lsof_s_end_says_whether_its_list_is_whole(
    monkeypatch: pytest.MonkeyPatch,
    code: int,
    prints: bytes,
    ports: frozenset[int] | None,
) -> None:
    monkeypatch.setattr(shut_ports_module.subprocess, "run", lsof_that(code, prints))
    assert listening_now() == ports


@pytest.mark.parametrize(
    "error",
    [FileNotFoundError(2, "No such file"), subprocess.TimeoutExpired("lsof", 10)],
    ids=["missing", "too_slow"],
)
def test_an_lsof_that_cannot_answer_gives_no_ports(
    monkeypatch: pytest.MonkeyPatch, error: Exception
) -> None:
    def run(argv: list[str], **options: object) -> subprocess.CompletedProcess[bytes]:
        raise error

    monkeypatch.setattr(shut_ports_module.subprocess, "run", run)
    assert listening_now() is None


@pytest.mark.mac
def test_the_mac_s_lsof_finds_a_port_this_process_listens_on() -> None:
    with socket.socket() as server:
        server.bind(("127.0.0.1", 0))
        server.listen()
        port = server.getsockname()[1]
        found = listening_now()
    assert found is not None and port in found
