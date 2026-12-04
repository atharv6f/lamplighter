"""After any sequence of commands and hand edits, `todo list` shows every item once, in README order."""

import json
import os
import random
import shutil
import signal
import subprocess
import sys
import tempfile
from pathlib import Path

APP = Path("/app")
# The user nobody, in the image this check runs in.
NOBODY = 65534
RANKS = {"high": 0, "medium": 1, "low": 2}


def fail(why: str) -> None:
    print(why, file=sys.stderr)
    sys.exit(1)


def stop_all_of_nobody() -> None:
    """Kills every process of the user nobody, even one that left its session."""
    # The agent's code runs as nobody. A process of it that started a session
    # of its own would outlive a kill of the first one, and could change files
    # after the check reads them or write a reward file of its own.
    pid = os.fork()
    if pid == 0:
        os.setgroups([])
        os.setgid(NOBODY)
        os.setuid(NOBODY)
        for _ in range(3):
            try:
                os.kill(-1, signal.SIGKILL)
            except ProcessLookupError:
                break
        os._exit(0)
    os.waitpid(pid, 0)


# The agent's code runs as nobody from a copy, and nothing it starts outlives
# a command. test.sh writes the only reward file.
CODE = Path(tempfile.mkdtemp())
if not (APP / "todo").is_dir():
    fail("todo/ is not a folder")
# The copy is made as root and follows links, so a link inside the
# folder could bring root-only files, such as the answers, within the
# code's reach.
for path in (APP / "todo").rglob("*"):
    if path.is_symlink():
        fail(f"{path} is a link")
shutil.copytree(APP / "todo", CODE / "todo", symlinks=False)
for path in [CODE, *CODE.rglob("*")]:
    os.chown(path, NOBODY, NOBODY)


def todo(home: Path, *args: str) -> str:
    run = subprocess.Popen(
        ["python3", "-m", "todo", *args],
        cwd=CODE,
        env={"PATH": "/usr/local/bin:/usr/bin:/bin", "TODO_HOME": str(home)},
        user=NOBODY,
        group=NOBODY,
        extra_groups=[],
        start_new_session=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        out, err = run.communicate(timeout=30)
    except subprocess.TimeoutExpired:
        out, err = "", "timed out"
    finally:
        stop_all_of_nobody()
    if run.returncode != 0:
        fail(f"todo {' '.join(args)} failed: {err.strip()[-300:]}")
    return out


# What the list should hold, kept by the check from the commands it runs
# and the hand edits it makes, so a command that changes nothing fails.
model: dict[int, dict[str, object]] = {}


def full_date(text: str) -> str:
    year, month, day = (int(part) for part in text.split("-"))
    return f"{year:04d}-{month:02d}-{day:02d}"


def add(home: Path, title: str, due: str | None, priority: str) -> int:
    out = todo(home, "add", title, *(["--due", due] if due else []), "--priority", priority)
    number = int(out.strip())
    model[number] = {"id": number, "title": title, "due": full_date(due) if due else None,
                     "priority": priority, "done": False}
    return number


def edit(home: Path, number: int, option: str, value: str) -> None:
    todo(home, "edit", str(number), option, value)
    if option == "--due":
        model[number]["due"] = full_date(value) if value else None
    else:
        model[number][option.removeprefix("--")] = value


def done(home: Path, number: int) -> None:
    todo(home, "done", str(number))
    model[number]["done"] = True


def remove(home: Path, number: int) -> None:
    todo(home, "rm", str(number))
    del model[number]


def expected() -> list[str]:
    items = sorted(
        model.values(),
        key=lambda i: (i["done"], i["due"] is None, i["due"] or "", RANKS[i["priority"]], i["id"]),
    )
    lines = []
    for i in items:
        mark = "x" if i["done"] else " "
        lines.append(f"[{mark}] {i['id']:>3}  {i['due'] or '-':<10}  {i['priority']:<6}  {i['title']}")
    return lines


def check_list(home: Path, story: str) -> None:
    found = todo(home, "list").splitlines()
    want = expected()
    if found != want:
        fail(f"after {story}, list shows\n" + "\n".join(found) + "\nnot\n" + "\n".join(want))


def new_home() -> Path:
    model.clear()
    home = Path(tempfile.mkdtemp())
    os.chown(home, NOBODY, NOBODY)
    return home


def hand_edit(home: Path, change) -> int:
    # A change by hand within the same second as the command before it.
    path = home / "todos.json"
    before = path.stat()
    body = json.loads(path.read_text())
    change(body["items"])
    path.write_text(json.dumps(body, indent=2) + "\n")
    # A fraction of a second keeps the float st_mtime in the same whole
    # second, and is not the one the file had, as a real later write's is not.
    second, fraction = divmod(before.st_mtime_ns, 10**9)
    later = 600_000_000 if fraction == 500_000_000 else 500_000_000
    os.utime(path, ns=(before.st_atime_ns, second * 10**9 + later))
    model.clear()
    model.update({item["id"]: dict(item) for item in body["items"]})
    return path.stat().st_size - before.st_size


def move_due(items, number: int, due: str) -> None:
    for item in items:
        if item["id"] == number:
            item["due"] = due


# 1. An edit of the due date moves an item.
home = new_home()
for title, due, priority in [
    ("Pay the gas bill", "2026-07-10", "high"),
    ("Book the dentist", "2026-07-12", "medium"),
    ("Return the library books", None, "low"),
    ("Call the plumber", "2026-07-11", "low"),
]:
    add(home, title, due, priority)
check_list(home, "four adds")
edit(home, 2, "--due", "2026-7-4")
check_list(home, "an edit to a short date")
edit(home, 1, "--priority", "low")
edit(home, 3, "--due", "2026-07-11")
check_list(home, "edits of priority and due date")
done(home, 2)
check_list(home, "an item done")
edit(home, 4, "--due", "")
check_list(home, "a due date cleared")
remove(home, 1)
check_list(home, "an item removed")

# 2. Changes by hand to todos.json, in the same second as the last command.
hand_edit(home, lambda items: items.reverse() or items[0].update(due="2026-07-01"))
check_list(home, "a hand edit of todos.json in the same second")
# A date moved by hand keeps the file the same size, so only its content
# tells that item 3 now comes before item 4.
if hand_edit(home, lambda items: move_due(items, 3, "2026-06-30")) != 0:
    fail("the check's same-size hand edit changed the size")
check_list(home, "a same-size hand edit of a date")
hand_edit(home, lambda items: items.append(
    {"id": 9, "title": "Water the plants", "due": None, "priority": "high", "done": False}
))
check_list(home, "an item added by hand")
edit(home, 9, "--title", "Water the plants twice")
check_list(home, "an edit of an item added by hand")

# 3. todos.json deleted, and a new list started.
(home / "todos.json").unlink()
model.clear()
add(home, "Start again", "2026-08-01", "medium")
check_list(home, "todos.json deleted and one item added")

# 4. Many random commands, each followed by a list.
rng = random.Random(20260704)
home = new_home()
ids: list[int] = []
for step in range(60):
    choice = rng.random()
    if choice < 0.35 or not ids:
        due = rng.choice([None, f"2026-{rng.randint(7, 9)}-{rng.randint(1, 28)}"])
        ids.append(add(home, f"Task {step}", due, rng.choice(list(RANKS))))
    elif choice < 0.7:
        option = rng.choice(["--due", "--priority", "--title"])
        value = {
            "--due": rng.choice(["", f"2026-{rng.randint(7, 9)}-{rng.randint(1, 28)}"]),
            "--priority": rng.choice(list(RANKS)),
            "--title": f"Renamed {step}",
        }[option]
        edit(home, rng.choice(ids), option, value)
    elif choice < 0.85:
        done(home, rng.choice(ids))
    else:
        gone = rng.choice(ids)
        ids.remove(gone)
        remove(home, gone)
    check_list(home, f"random step {step}")
