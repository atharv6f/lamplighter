"""The crash point table says, for every member of every port, whether it is a write.

A port method added without a row fails here, so a later layer cannot add
a write that no crash test kills at.
"""

import importlib
import inspect
import pkgutil
import typing

import pytest

import lamplighter.ports
from lamplighter.core import event_types
from tests.crash_points import EVENT_TYPES, READS, WRITES, points_of


def _protocols() -> dict[str, type]:
    found: dict[str, type] = {}
    for module_info in pkgutil.iter_modules(lamplighter.ports.__path__):
        module = importlib.import_module(f"lamplighter.ports.{module_info.name}")
        for name, value in vars(module).items():
            if (
                inspect.isclass(value)
                and getattr(value, "_is_protocol", False)
                and value.__module__ == module.__name__
            ):
                found[name] = value
    return found


def _listed() -> dict[str, set[str]]:
    listed = {port: set(methods) for port, methods in READS.items()}
    for write in WRITES:
        listed.setdefault(write.port, set()).add(write.method)
    return listed


def test_every_member_of_every_port_is_a_write_or_a_read() -> None:
    listed = _listed()
    missing = [
        f"{port}.{member}"
        for port, protocol in sorted(_protocols().items())
        for member in sorted(typing.get_protocol_members(protocol))
        if member not in listed.get(port, set())
    ]
    assert missing == [], f"not in tests/crash_points.py: {missing}"


def test_every_row_names_a_member_that_exists() -> None:
    protocols = _protocols()
    unknown = [
        f"{port}.{member}"
        for port, members in sorted(_listed().items())
        for member in sorted(members)
        if port not in protocols
        or member not in typing.get_protocol_members(protocols[port])
    ]
    assert unknown == [], f"no such port member: {unknown}"


def test_no_member_is_both_a_write_and_a_read() -> None:
    both = [
        f"{write.port}.{write.method}"
        for write in WRITES
        if write.method in READS.get(write.port, frozenset())
    ]
    assert both == []
    pairs = [(write.port, write.method) for write in WRITES]
    assert len(pairs) == len(set(pairs))


def test_one_short_name_stands_for_one_port() -> None:
    ports_of: dict[str, set[str]] = {}
    for write in WRITES:
        ports_of.setdefault(write.short, set()).add(write.port)
    assert {short: ports for short, ports in ports_of.items() if len(ports) > 1} == {}


def test_the_event_types_are_those_the_code_writes() -> None:
    # Every event the code makes takes its version from this mapping.
    written = set(event_types.READ_VERSION)
    named = {
        value
        for name, value in vars(event_types).items()
        if name.isupper() and isinstance(value, str)
    }
    assert named <= written
    assert sorted(written - EVENT_TYPES) == [], "add these to EVENT_TYPES"
    assert sorted(EVENT_TYPES - written) == [], "no such event type"


def test_a_counted_call_names_its_crash_points() -> None:
    assert points_of("effects.mark_undone") == ("effects.mark_undone",)
    assert points_of("tools.apply put") == ("tools.apply",)
    assert points_of("log.append run_started,user_message") == (
        "log.append:run_started",
        "log.append:user_message",
    )
    assert points_of("effects.effects_of") == ()


def test_an_append_of_a_type_only_the_act_store_saves_raises() -> None:
    # The log has no point for it, so such an append would never be killed at.
    with pytest.raises(ValueError, match="session_named"):
        points_of("log.append run_started,session_named")


def test_a_counted_call_named_for_no_port_raises() -> None:
    # A write under a wrong name would otherwise never be killed at.
    with pytest.raises(ValueError, match="ledger.mark_undone"):
        points_of("ledger.mark_undone")
