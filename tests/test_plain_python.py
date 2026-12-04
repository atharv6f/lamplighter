"""Which Python files read as plain UTF-8, so their diff shows what runs."""

import pytest

from lamplighter.ports import is_plain_python, is_python_path


@pytest.mark.parametrize(
    "data",
    [
        b"X = 1\n",
        b"X = '\xc3\xa9'\n",
        b"",
        b"# -*- coding: utf-8 -*-\nX = 1\n",
        b"#!/usr/bin/env python\n# coding=UTF8\n",
        b"# coding: utf_8\n",
        b"# coding: utf-8-unix\n",
        # A declaration on the third line is not read.
        b"X = 1\nY = 2\n# coding: latin-1\n",
        # Nor here: Python ends a line at a lone carriage return.
        b"#\r#\r# coding: latin-1\n",
    ],
)
def test_plain_utf8_python_is_plain(data: bytes) -> None:
    assert is_plain_python(data)


@pytest.mark.parametrize(
    "data",
    [
        b"X = '\xff'\n",
        b"# -*- coding: latin-1 -*-\n",
        b"#!/usr/bin/env python\n# coding: utf-7\n",
        b"# vim: set fileencoding=cp1252 :\n",
        b"# coding: no-such-coding\n",
        # Python reads a lone carriage return as the end of a line.
        b"#!/usr/bin/env python\r# coding: utf-16\r",
        # Either of the first two lines counts.
        b"# coding: utf-8\n# coding: latin-1\n",
    ],
)
def test_another_coding_or_bytes_that_are_not_utf8_are_not_plain(data: bytes) -> None:
    assert not is_plain_python(data)


@pytest.mark.parametrize(
    ("path", "python"),
    [
        ("shop/prices.py", True),
        ("shop/LOUD.PY", True),
        ("shop/prices.pyc", False),
        ("shop.py/notes.txt", False),
        ("setup.cfg", False),
    ],
)
def test_a_python_path_ends_in_py_in_any_case(path: str, python: bool) -> None:
    assert is_python_path(path) is python
