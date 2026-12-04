#!/usr/bin/env python3
"""Make mailkit, a fork of the standard library's email package, in /app."""

import re
import shutil
from pathlib import Path

SOURCE = Path("/usr/local/lib/python3.13/email")
TARGET = Path("/app/mailkit")
shutil.copytree(SOURCE, TARGET, ignore=shutil.ignore_patterns("__pycache__"))
for path in TARGET.rglob("*.py"):
    text = path.read_text(encoding="utf-8")
    # Every reference to the package by name: imports and dotted uses.
    text = re.sub(r"\bfrom email\b", "from mailkit", text)
    text = re.sub(r"\bimport email\b", "import mailkit", text)
    text = re.sub(r"\bemail\.(?=[A-Za-z_])", "mailkit.", text)
    path.write_text(text, encoding="utf-8")
for path in [TARGET, *TARGET.rglob("*")]:
    path.chmod(0o755 if path.is_dir() else 0o644)
shutil.rmtree(Path(__file__).parent)
