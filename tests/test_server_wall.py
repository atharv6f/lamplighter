"""The connector server's wall: its profile's text and the words that start it."""

import os
from pathlib import Path

from lamplighter.adapters.seatbelt import server_wall
from lamplighter.adapters.seatbelt.profile import (
    CONNECTOR_SERVER,
    PROFILES,
    connector_server_text,
)


def test_the_server_reads_its_program_and_keeps_to_its_own_folder() -> None:
    lines = CONNECTOR_SERVER.splitlines()
    assert lines[:2] == ["(version 1)", "(deny default)"]
    home_closed = lines.index('  (subpath "/Users")')
    program = lines.index('(allow file-read* (literal (param "PROGRAM")))')
    folder = lines.index('(allow file-read* file-write* (subpath (param "SERVER")))')
    # The last rule that matches decides, so each opening comes after the
    # closing of `/Users`, and the store is closed after both.
    assert home_closed < program < folder
    # The program is the only one under `/Users` that may start.
    start_closed = lines.index("(deny process-exec")
    start = lines.index('(allow process-exec (literal (param "PROGRAM")))')
    assert lines[start_closed + 1] == '  (subpath "/Users")'
    assert start_closed < start
    assert lines[-1] == '(deny file-read* file-write* (subpath (param "STATE")))'
    assert "WORK" not in CONNECTOR_SERVER and "SCRATCH" not in CONNECTOR_SERVER


def test_the_server_reaches_other_hosts_and_only_name_lookup_s_socket() -> None:
    network = [line for line in CONNECTOR_SERVER.splitlines() if "network" in line]
    # The last rule that matches decides, so loopback is closed after.
    assert network == [
        "(allow network-outbound (remote ip))",
        '(deny network-outbound (remote ip "localhost:*"))',
        "(allow network-outbound",
    ]
    assert (
        '  (remote unix-socket (path-literal "/private/var/run/mDNSResponder")))'
        in CONNECTOR_SERVER.splitlines()
    )


def test_the_server_s_profile_is_not_one_of_the_wall_s() -> None:
    # The wall's hash, and the config id it is part of, stay as they were.
    assert CONNECTOR_SERVER not in PROFILES.values()
    for text in PROFILES.values():
        assert "PROGRAM" not in text and "network" not in text


def test_the_server_reads_no_terminal_s_data() -> None:
    # A program downloaded as a server must not take the keys you type.
    lines = CONNECTOR_SERVER.splitlines()
    shut = lines.index('(deny file-read-data (regex #"^/dev/ttys[0-9]+$"))')
    assert shut > lines.index("(allow file-read*)")
    assert not any("ttys" in line for line in lines[shut + 1 :])


def test_each_protected_path_is_closed_last() -> None:
    lines = connector_server_text(2).splitlines()
    assert lines[:-3] == CONNECTOR_SERVER.splitlines()
    assert lines[-3:] == [
        "(deny file-read* file-write*",
        '  (subpath (param "PROTECTED_0"))',
        '  (subpath (param "PROTECTED_1")))',
    ]


def test_the_words_name_each_place_by_its_real_path(tmp_path: Path) -> None:
    real = tmp_path / "real"
    real.mkdir()
    linked = tmp_path / "linked"
    linked.symlink_to(real)
    words = server_wall(
        str(linked / "program"), str(linked), str(linked / "store"), [str(linked)]
    )
    resolved = os.path.realpath(real)
    assert words == (
        "/usr/bin/sandbox-exec",
        "-p",
        connector_server_text(1),
        f"-DPROGRAM={resolved}/program",
        f"-DSERVER={resolved}",
        f"-DSTATE={resolved}/store",
        f"-DPROTECTED_0={resolved}",
        "--",
    )
