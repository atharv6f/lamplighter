"""Made-up repositories, rules and small helpers for the workspace tests."""

import asyncio
from collections.abc import Coroutine
from pathlib import Path
from typing import Any

from lamplighter.adapters.in_memory import MadeUpRepo
from lamplighter.ports import (
    Failure,
    Snapshot,
    TestRules,
    WorkspaceHandle,
    WorkspaceInfo,
    WorkspaceRequest,
)

# A made-up project: a module, its tests, and a readme.
SHOP_MAIN = {
    "README.md": b"A made-up shop.\n",
    "shop/__init__.py": b"",
    "shop/prices.py": b"def total(items):\n    return sum(items)\n",
    "tests/test_prices.py": (
        b"from shop.prices import total\n\n\ndef test_total():\n"
        b"    assert total([1, 2]) == 3\n"
    ),
}
# A branch that adds a discount, as a pull request would.
SHOP_DISCOUNT = {
    **SHOP_MAIN,
    "shop/discount.py": b"def off(price):\n    return price * 0.9\n",
}

# A branch with a conftest.py of its own beside the code.
SHOP_FIXTURES = {
    **SHOP_MAIN,
    "shop/conftest.py": b"import pytest\n",
}

SHOP = MadeUpRepo(
    branches={"main": SHOP_MAIN, "discount": SHOP_DISCOUNT, "fixtures": SHOP_FIXTURES}
)
REPOS = {"shop": SHOP}

CODE_RULES = TestRules(
    repo="shop",
    command=("python", "-m", "pytest", "-q"),
    seconds=600,
    protected=("tests", "pyproject.toml"),
    runner_files=("conftest.py", "sitecustomize.py", "usercustomize.py"),
    modules=("pytest",),
    env="none",
    loopback=False,
    record=("shop",),
    max_lines=None,
    max_files=None,
)
REVIEW_RULES = TestRules(
    repo="shop",
    command=("python", "-m", "pytest", "-q"),
    seconds=600,
    protected=(),
    runner_files=(),
    modules=(),
    env="none",
    loopback=False,
    record=("shop",),
    max_lines=None,
    max_files=None,
)

NOW = "2026-11-29T10:00:00.000Z"
LATER = "2026-11-29T10:05:00.000Z"


def code_request(base: str | None = None, job: str | None = None) -> WorkspaceRequest:
    return WorkspaceRequest(
        repo="shop",
        base=base,
        head=None,
        mode="code",
        pull=None,
        private=False,
        head_is_own=False,
        job=job,
    )


def run[T](call: Coroutine[Any, Any, T]) -> T:
    return asyncio.run(call)


def made(result: WorkspaceHandle | Failure) -> WorkspaceHandle:
    assert isinstance(result, WorkspaceHandle), result
    return result


def saved(result: Snapshot | None | Failure) -> Snapshot:
    assert isinstance(result, Snapshot), result
    return result


def failed(result: object) -> Failure:
    assert isinstance(result, Failure), f"expected a failure, got {result!r}"
    return result


def listed(result: tuple[WorkspaceInfo, ...] | Failure) -> tuple[WorkspaceInfo, ...]:
    assert not isinstance(result, Failure), result
    return result


def files_in(folder: Path) -> dict[str, bytes]:
    """Give every file under a folder as its path to its bytes.

    Links are left out, and so is a copy's own `.git`, which is the
    agent's and never saved.
    """
    return {
        path.relative_to(folder).as_posix(): path.read_bytes()
        for path in sorted(folder.rglob("*"))
        if path.is_file()
        and not path.is_symlink()
        and path.relative_to(folder).parts[0] != ".git"
    }
