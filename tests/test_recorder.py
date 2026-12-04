"""The line recorder, loaded as `sitecustomize` by a child Python."""

import json
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from lamplighter.adapters.test_runner import RECORDER

# A made-up module. Lines: 4 `def`, 5-7 the body of `total`, 9-11 a
# decorated function whose first line is its decorator, 14 a class body
# line, 16-17 a method no test calls.
SHOP = textwrap.dedent(
    """\
    import functools


    def total(prices, discount):
        if discount:
            return sum(prices) - discount
        return sum(prices)

    @functools.cache
    def tax():
        return 2

    class Cart:
        size = 3

        def add(self, price):
            return price
    """
)


def tree(tmp_path: Path) -> Path:
    root = tmp_path / "tree"
    (root / "shop").mkdir(parents=True)
    (root / "shop" / "__init__.py").write_text("")
    (root / "shop" / "prices.py").write_text(SHOP)
    (root / "shop" / "other.py").write_text("def spare():\n    return 1\n")
    return root


def run(
    tmp_path: Path,
    script: str,
    listed: str = "shop/prices.py\n",
    leave_out: str = "",
    flags: tuple[str, ...] = (),
    later: str = "",
    root_link: bool = False,
) -> dict[str, dict[str, list[int]]]:
    """Run the script in a child Python with the recorder, and merge its records."""
    root = tmp_path / "tree"
    if not root.exists():
        tree(tmp_path)
    folder, out = tmp_path / "recorder", tmp_path / "out"
    folder.mkdir()
    out.mkdir()
    shutil.copy(RECORDER, folder / "sitecustomize.py")
    (folder / "files").write_text(listed)
    variables = {
        "PYTHONPATH": f"{folder}:{later}" if later else str(folder),
        "LAMPLIGHTER_RECORD_ROOT": str(linked(root) if root_link else root),
        "LAMPLIGHTER_RECORD_OUT": str(out),
        "LAMPLIGHTER_RECORD_LIST": str(folder / "files"),
    }
    env = {name: value for name, value in variables.items() if name != leave_out}
    ran = subprocess.run(
        [sys.executable, *flags, "-c", textwrap.dedent(script)],
        cwd=root,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert ran.returncode == 0, ran.stderr
    assert ran.stderr == ""
    return merged(out)


def linked(root: Path) -> Path:
    link = root.parent / "link"
    link.symlink_to(root, target_is_directory=True)
    return link


def merged(out: Path) -> dict[str, dict[str, list[int]]]:
    found: dict[str, dict[str, list[int]]] = {}
    for written in sorted(out.glob("lines-*.json")):
        for path, seen in json.loads(written.read_text()).items():
            into = found.setdefault(path, {"lines": seen["lines"], "ran": []})
            into["ran"] = sorted({*into["ran"], *seen["ran"]})
    return found


def test_the_lines_of_function_bodies_and_those_a_call_ran(tmp_path: Path) -> None:
    seen = run(tmp_path, "from shop.prices import total, tax\ntotal([4, 5], 0)\ntax()")
    # Neither a `def`, a decorator, nor the class body is a function line.
    assert seen == {"shop/prices.py": {"lines": [5, 6, 7, 11, 17], "ran": [5, 7, 11]}}


def test_a_file_only_imported_ran_no_function_line(tmp_path: Path) -> None:
    seen = run(tmp_path, "import shop.prices")
    assert seen["shop/prices.py"]["ran"] == []


def test_a_file_not_on_the_list_is_not_recorded(tmp_path: Path) -> None:
    seen = run(tmp_path, "from shop.other import spare\nspare()")
    assert set(seen) == {"shop/prices.py"}


def test_each_python_the_run_starts_writes_its_own_record(tmp_path: Path) -> None:
    script = """\
        import subprocess, sys
        from shop.prices import total
        total([1], 0)
        child = "from shop.prices import total; total([1], 2)"
        subprocess.run([sys.executable, "-c", child], check=True)
        """
    seen = run(tmp_path, script)
    assert len(list((tmp_path / "out").glob("lines-*.json"))) == 2
    assert seen["shop/prices.py"]["ran"] == [5, 6, 7]


def test_a_coverage_tool_may_still_claim_its_own_id(tmp_path: Path) -> None:
    script = """\
        import sys
        sys.monitoring.use_tool_id(sys.monitoring.COVERAGE_ID, "a coverage tool")
        from shop.prices import tax
        tax()
        """
    assert run(tmp_path, script)["shop/prices.py"]["ran"] == [11]


def test_with_no_free_tool_id_it_records_nothing(tmp_path: Path) -> None:
    # Without `site`, the recorder loads only when the script imports it,
    # after the script has taken both ids it could use.
    script = """\
        import sys
        for tool in (3, 4):
            sys.monitoring.use_tool_id(tool, "another tool")
        import sitecustomize
        from shop.prices import tax
        tax()
        """
    assert run(tmp_path, script, flags=("-S",)) == {}
    assert list((tmp_path / "out").iterdir()) == []


def test_a_listed_file_that_is_not_python_has_no_lines(tmp_path: Path) -> None:
    listed = "shop/prices.py\nshop/broken.py\n"
    (tree(tmp_path) / "shop" / "broken.py").write_text("def broken(:\n")
    seen = run(tmp_path, "import shop.prices", listed)
    assert seen["shop/broken.py"] == {"lines": [], "ran": []}


@pytest.mark.parametrize(
    "missing",
    ["LAMPLIGHTER_RECORD_ROOT", "LAMPLIGHTER_RECORD_OUT", "LAMPLIGHTER_RECORD_LIST"],
)
def test_without_each_variable_it_writes_nothing(tmp_path: Path, missing: str) -> None:
    script = "from shop.prices import tax\ntax()"
    assert run(tmp_path, script, leave_out=missing) == {}
    assert list((tmp_path / "out").iterdir()) == []
    assert list((tmp_path / "tree").glob("lines-*")) == []


def test_at_its_start_it_loads_no_module_python_had_not(tmp_path: Path) -> None:
    # The script fails, so `run` fails, when a module was loaded that the
    # same Python started without the recorder does not load.
    alone = subprocess.run(
        [sys.executable, "-c", "import sys; print(sorted(sys.modules))"],
        env={},
        capture_output=True,
        text=True,
        check=True,
    )
    script = f"""\
        import sys
        extra = set(sys.modules) - set({alone.stdout.strip()})
        assert extra <= {{"sitecustomize", "atexit"}}, extra
        """
    run(tmp_path, script)
    run(tmp_path / "off", script, leave_out="LAMPLIGHTER_RECORD_LIST")


def test_a_test_that_patches_os_still_runs_and_is_recorded(tmp_path: Path) -> None:
    script = """\
        import os

        def patched(*args, **kwargs):
            raise RuntimeError("the recorder called a patched function")

        os.path.realpath = os.path.normpath = os.lstat = os.stat = patched
        from shop.prices import tax
        tax()
        """
    assert run(tmp_path, script)["shop/prices.py"]["ran"] == [11]


def test_a_record_never_writes_over_one_already_there(tmp_path: Path) -> None:
    script = """\
        import os
        taken = f"../out/lines-{os.getpid()}-0.json"
        with open(taken, "w") as written:
            written.write('{"shop/prices.py": {"lines": [], "ran": [6]}}')
        from shop.prices import tax
        tax()
        """
    assert run(tmp_path, script)["shop/prices.py"]["ran"] == [6, 11]
    assert len(list((tmp_path / "out").glob("lines-*.json"))) == 2


def test_the_sitecustomize_it_hides_still_runs(tmp_path: Path) -> None:
    hidden = tmp_path / "hidden"
    hidden.mkdir()
    (hidden / "sitecustomize.py").write_text(
        "import os\nos.environ['HIDDEN'] = 'ran'\n"
    )
    script = """\
        import os
        assert os.environ["HIDDEN"] == "ran"
        from shop.prices import tax
        tax()
        """
    seen = run(tmp_path, script, later=str(hidden))
    assert seen["shop/prices.py"]["ran"] == [11]


def test_a_root_given_through_a_link_names_the_files_python_imports(
    tmp_path: Path,
) -> None:
    # The script imports from the real folder, its working folder, while
    # the root it was given leads there through a link.
    seen = run(tmp_path, "from shop.prices import tax\ntax()", root_link=True)
    assert seen["shop/prices.py"]["ran"] == [11]


def test_files_imported_through_the_linked_root_are_named_too(tmp_path: Path) -> None:
    script = """\
        import os, sys
        sys.path.insert(0, os.environ["LAMPLIGHTER_RECORD_ROOT"])
        from shop.prices import tax
        assert tax.__wrapped__.__code__.co_filename.startswith(sys.path[0])
        tax()
        """
    seen = run(tmp_path, script, root_link=True)
    assert seen["shop/prices.py"]["ran"] == [11]
