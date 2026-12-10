"""Probe, not for merging: how a profile's form changes its start with many paths."""

import os
import subprocess
import tempfile
import time

import pytest

pytestmark = pytest.mark.sandbox


def _escaped(path: str) -> str:
    return "".join("\\." if c == "." else c for c in path)


def _profile(paths: list[str], form: str) -> str:
    quoted = [f'(literal "{p}")' for p in paths]
    head = "(version 1)\n(allow default)\n"
    if form == "regex-alt":
        folder = paths[0].rsplit("/", 1)[0]
        names = "|".join(_escaped(p.rsplit("/", 1)[1]) for p in paths)
        return head + f'(deny file-write* (regex #"^{_escaped(folder)}/({names})$"))'
    if form.startswith("regex-chunks-"):
        size = int(form.rsplit("-", 1)[1])
        folder = paths[0].rsplit("/", 1)[0]
        names = [_escaped(p.rsplit("/", 1)[1]) for p in paths]
        lines = [
            f'(deny file-write* (regex #"^{_escaped(folder)}/('
            + "|".join(names[i : i + size])
            + ')$"))'
            for i in range(0, len(names), size)
        ]
        return head + "\n".join(lines)
    if form == "regex-each":
        return head + "\n".join(
            f'(deny file-write* (regex #"^{_escaped(p)}$"))' for p in paths
        )
    if form == "regex-each-bracket":
        return head + "\n".join(
            f'(deny file-write* (regex #"^{p.replace(".", "[.]")}$"))' for p in paths
        )
    if form == "subpath":
        folder = paths[0].rsplit("/", 1)[0]
        return head + f'(deny file-write* (subpath "{folder}"))'
    if form == "rule-each":
        return head + "\n".join(f"(deny file-write* {q})" for q in quoted)
    if form == "one-rule":
        return head + "(deny file-write*\n" + "\n".join(quoted) + ")"
    if form == "require-any":
        return head + "(deny file-write* (require-any\n" + "\n".join(quoted) + "))"
    size = 500
    chunks = [quoted[i : i + size] for i in range(0, len(quoted), size)]
    return head + "\n".join("(deny file-write*\n" + "\n".join(c) + ")" for c in chunks)


def _run(profile: str, *argv: str) -> tuple[int, float]:
    with tempfile.NamedTemporaryFile("w", suffix=".sb", delete=False) as file:
        file.write(profile)
    started = time.monotonic()
    try:
        done = subprocess.run(
            ["/usr/bin/sandbox-exec", "-f", file.name, *argv],
            capture_output=True,
            timeout=120,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return -999, time.monotonic() - started
    took = time.monotonic() - started
    os.unlink(file.name)
    if done.returncode == 65:
        print("refused:", done.stderr.decode(errors="replace")[:300])
    return done.returncode, took


def test_probe_forms() -> None:
    seen: list[str] = []
    root = os.path.realpath(tempfile.mkdtemp())
    forms = (
        "regex-each",
        "regex-each-bracket",
        "regex-chunks-10",
        "regex-chunks-50",
        "regex-chunks-200",
    )
    for count in (1_000, 4_000, 20_000):
        paths = [f"{root}/tests/test_{n:05d}.py" for n in range(count)]
        os.makedirs(f"{root}/tests", exist_ok=True)
        for form in forms:
            profile = _profile(paths, form)
            code, took = _run(profile, "/usr/bin/true")
            frozen, _ = _run(profile, "/usr/bin/touch", paths[-1])
            first, _ = _run(profile, "/usr/bin/touch", paths[0])
            other, _ = _run(profile, "/usr/bin/touch", f"{root}/tests/open.py")
            seen.append(
                f"{count} {form}: true={code} in {took:.2f}s,"
                f" last frozen touch={frozen}, first={first}, open touch={other}"
            )
    raise AssertionError(" | ".join(seen))
