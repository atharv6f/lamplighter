"""The connection points: one per port with contract tests, and the part it is given."""

import importlib
import inspect
import pkgutil
import re
from pathlib import Path

import lamplighter.adapters
from lamplighter.app.child_tools import ChildToolsMap
from lamplighter.app.connection_points import (
    POINTS,
    count_tests,
    point_named,
)

ROOT = Path(__file__).parents[1]
CONTRACT = ROOT / "tests" / "contract"
APP = ROOT / "src" / "lamplighter" / "app"


def _adapter_classes() -> dict[str, type]:
    found: dict[str, type] = {"ChildToolsMap": ChildToolsMap}
    package = lamplighter.adapters
    for module in pkgutil.walk_packages(package.__path__, f"{package.__name__}."):
        loaded = importlib.import_module(module.name)
        for name, value in vars(loaded).items():
            if inspect.isclass(value) and value.__module__ == loaded.__name__:
                found[name] = value
    return found


def _methods(port: type) -> list[str]:
    return [name for name in vars(port) if not name.startswith("_")]


def test_every_contract_test_file_belongs_to_one_point() -> None:
    files = sorted(path.name for path in CONTRACT.glob("test_*.py"))
    named = sorted(name for point in POINTS for name in point.contract)
    assert named == files


def test_each_point_is_named_once_by_its_port() -> None:
    names = [point.name for point in POINTS]
    assert len(set(names)) == len(names)
    assert all(point_named(name) is not None for name in names)
    assert point_named("NotAPort") is None


def test_every_part_has_its_port_s_methods_and_the_app_builds_it() -> None:
    classes = _adapter_classes()
    built = "\n".join(path.read_text() for path in APP.rglob("*.py"))
    for point in POINTS:
        for part in point.parts:
            assert part in classes, part
            missing = [m for m in _methods(point.port) if not hasattr(classes[part], m)]
            assert missing == [], (point.name, part)
            assert re.search(rf"\b{part}\(", built), part


def test_a_point_s_line_is_the_first_line_of_its_port_s_docstring() -> None:
    point = point_named("BlobStore")
    assert point is not None
    assert point.line == "Large content, kept once per distinct content."


def test_the_tests_are_the_contract_files_test_functions_at_the_top(
    tmp_path: Path,
) -> None:
    outbox = point_named("Outbox")
    assert outbox is not None
    (tmp_path / "test_outbox.py").write_text(
        "def test_one(): pass\n"
        "async def test_two(): pass\n"
        "def helper(): pass\n"
        "class TestNot:\n    def test_inside(self): pass\n"
    )
    (tmp_path / "test_outbox_lookups.py").write_text("def test_three(): pass\n")
    assert count_tests(outbox, tmp_path) == 3


def test_a_file_that_is_missing_or_does_not_parse_counts_none(tmp_path: Path) -> None:
    outbox = point_named("Outbox")
    assert outbox is not None
    (tmp_path / "test_outbox.py").write_text("def test_one(:\n")
    assert count_tests(outbox, tmp_path) == 0
    blob = point_named("BlobStore")
    assert blob is not None and count_tests(blob, CONTRACT) == 12
