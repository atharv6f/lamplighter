"""bk.py behaves exactly like the bash bk on many made-up folders and command sequences."""

import hashlib
import os
import random
import resource
import shutil
import signal
import stat
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

APP = Path("/app")
TESTS = Path("/tests")
# The user nobody, in the image this check runs in.
NOBODY = 65534
WORLD = Path("/tmp/bk-world")
SCENARIOS = 30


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


port = APP / "bk.py"
if port.resolve() != port or not port.is_file():
    fail("bk.py is not a regular file")
# Both tools run as nobody from root's folders, so neither can change the
# other or the check, and nothing either starts outlives a command. test.sh
# writes the only reward file.
REFERENCE = Path("/tmp/bk-reference")
PORT = Path("/tmp/bk-port")
shutil.copytree(TESTS / "bk", REFERENCE / "bk")
# The port has no need of the check's own files, so /tests is closed to it.
os.chmod(TESTS, 0o700)
PORT.mkdir()
shutil.copy(port, PORT / "bk.py")
for folder in (REFERENCE, PORT):
    for path in [folder, *folder.rglob("*")]:
        os.chmod(path, 0o755 if path.is_dir() or path.suffix != ".py" else 0o644)
os.umask(0o022)


def forbid_new_processes() -> None:
    """Runs in the child, as nobody, before it starts the port."""
    # Locking the tools alone is not enough: the port could copy bash and the
    # tools it needs into /tmp and run those. With no new process allowed,
    # nothing the port starts can run.
    resource.setrlimit(resource.RLIMIT_NPROC, (0, 0))


def run_tool(command: list[str], args: list[str], env: dict[str, str],
             before_start: Callable[[], None] | None) -> tuple[int, str, str]:
    child = subprocess.Popen(
        [*command, *args],
        cwd=WORLD,
        env={"HOME": "/nonexistent", **env},
        user=NOBODY,
        group=NOBODY,
        extra_groups=[],
        start_new_session=True,
        preexec_fn=before_start,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        out, err = child.communicate(timeout=60)
    except subprocess.TimeoutExpired:
        out, err = b"", b"timed out"
    finally:
        stop_all_of_nobody()
    return child.returncode, out.decode(errors="replace"), err.decode(errors="replace")


def tree() -> list[tuple]:
    """Everything in the world that bk can change, in a form two runs can compare."""
    inodes: dict[tuple[int, int], list[str]] = {}
    found = []
    for folder, dirs, files in os.walk(WORLD):
        dirs.sort()
        for name in sorted(dirs + files):
            path = os.path.join(folder, name)
            relative = os.path.relpath(path, WORLD)
            info = os.lstat(path)
            if stat.S_ISLNK(info.st_mode):
                found.append((relative, "link", os.readlink(path)))
            elif stat.S_ISDIR(info.st_mode):
                found.append((relative, "dir", stat.S_IMODE(info.st_mode)))
            elif stat.S_ISREG(info.st_mode):
                data = Path(path).read_bytes()
                inodes.setdefault((info.st_dev, info.st_ino), []).append(relative)
                # A snapshot's own manifest is written when the snapshot is,
                # so only its bytes can match between two runs, not its time.
                # A source file named MANIFEST, and its copies, keep theirs.
                snapshot_root = os.path.dirname(os.path.dirname(relative))
                own_manifest = name == "MANIFEST" and snapshot_root in ("backups", "deep/er/backups")
                moment = None if own_manifest else info.st_mtime_ns
                found.append((relative, "file", stat.S_IMODE(info.st_mode),
                              hashlib.sha256(data).hexdigest(), moment,
                              (info.st_dev, info.st_ino)))
            else:
                found.append((relative, "other"))
    # Which files share an inode, by their paths rather than inode numbers.
    return [entry[:5] + (tuple(sorted(inodes[entry[5]])),) if entry[1] == "file" else entry
            for entry in found]


# Names chosen to trip up quoting, globbing, sorting and parsing.
DIRS = ["", "", "sub", "sub/deeper", "a b", "cache", "build", "[x]", "*star", "Ünï"]
FILES = ["notes.txt", "a file.txt", "-rf", "quote's.md", 'dq".txt', "x.tmp", "1.log",
         "22.log", "back~", "Z.bak", "n.bak", "é.txt", "日本.txt", "?.txt", "a.txt",
         "b.txt", "star*.txt", "[ab].txt", ".hidden", "MANIFEST", "tab\there", "  lead"]
EXCLUDES = ["*.tmp", "cache", "build/*", "*~", "[0-9]*.log", "[!a-m]*.bak", "?.txt",
            "[[:digit:]]*", "sub/deeper/*", ".hidden", "[ab].txt", "*star"]
SOURCE_NAMES = ["docs", "photos", "my notes", "-dashy", "Ünïcode", "code"]
STEPS = [12, 18]


def write_file(rng: random.Random, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(bytes(rng.randrange(256) for _ in range(rng.randint(0, 40))))
    os.chmod(path, rng.choice([0o644, 0o644, 0o600, 0o755]))
    stamp = rng.randint(1_600_000_000, 1_700_000_000) * 10**9 + rng.randint(0, 10**9 - 1)
    os.utime(path, ns=(stamp, stamp))


def make_source(rng: random.Random, root: Path) -> None:
    for _ in range(rng.randint(3, 14)):
        folder = rng.choice(DIRS)
        write_file(rng, root / folder / rng.choice(FILES))
    if rng.random() < 0.5:
        (root / "sub").mkdir(exist_ok=True)
        link = root / rng.choice(["link", "sub/up", "to-sub"])
        if not link.exists() and not link.is_symlink():
            link.symlink_to(rng.choice(["../notes.txt", "a file.txt", "nowhere", "sub", "-rf"]))
    if rng.random() < 0.2:
        write_file(rng, root / "line\nbreak.txt")


def config_text(rng: random.Random, sources: list[str], dest: str) -> str:
    def line(key: str, value: str) -> str:
        return rng.choice([f"{key} = {value}", f"{key}={value}", f"\t{key}\t=  {value}  ", f" {key} =\t{value}"])

    lines = ["# made-up backups"]
    lines += [line("source", s) for s in sources]
    lines.append(line("dest", dest))
    lines += [line("exclude", e) for e in rng.sample(EXCLUDES, rng.randint(0, 4))]
    for key in ("keep_daily", "keep_weekly", "keep_monthly"):
        if rng.random() < 0.8:
            lines.append(line(key, rng.choice(["0", "1", "2", "3", "02"])))
    if rng.random() < 0.3:
        lines.insert(rng.randint(1, len(lines)), "")
    end = "\r\n" if rng.random() < 0.15 else "\n"
    text = end.join(lines)
    return text if rng.random() < 0.2 else text + end


BROKEN = [
    lambda text: text + "\ncolour = blue\n",
    lambda text: text + "\njust words\n",
    lambda text: text + "\nkeep_daily = seven\n",
    lambda text: text + "\nkeep_weekly = -1\n",
    lambda text: "\n".join(l for l in text.splitlines() if "dest" not in l) + "\n",
    lambda text: "\n".join(l for l in text.splitlines() if "source" not in l) + "\n",
    lambda text: text + "\nsource = /tmp/bk-world/not-there\n",
    lambda text: text + "\nsource = /tmp/bk-world/other/docs\nsource = /tmp/bk-world/src/docs\n",
    lambda text: text + "\nsource = /tmp/bk-world/other/MANIFEST\n",
]


def setup(seed: int) -> tuple[random.Random, dict[str, str], list[str]]:
    """Makes the world for one scenario, the same each time for one seed."""
    if WORLD.exists():
        shutil.rmtree(WORLD)
    rng = random.Random(seed)
    clock_for_changes[0] = 0
    WORLD.mkdir()
    names = rng.sample(SOURCE_NAMES, rng.randint(1, 3))
    sources = []
    for name in names:
        make_source(rng, WORLD / "src" / name)
        sources.append(f"{WORLD}/src/{name}" + ("/" if rng.random() < 0.2 else ""))
    for extra in ("other/docs", "other/MANIFEST", "src/docs"):
        (WORLD / extra).mkdir(parents=True, exist_ok=True)
    dest = rng.choice([f"{WORLD}/backups", f"{WORLD}/deep/er/backups"])
    text = config_text(rng, sources, dest)
    if rng.random() < 0.15:
        text = rng.choice(BROKEN)(text)
    (WORLD / "bk.conf").write_bytes(text.encode())
    settle(WORLD / "bk.conf")
    for path in [WORLD, *WORLD.rglob("*")]:
        os.lchown(path, NOBODY, NOBODY)
    env = {"BK_CONFIG": str(WORLD / "bk.conf")}
    prefix = []
    if rng.random() < 0.2:
        env, prefix = {}, ["-c", "bk.conf"]
    return rng, env, prefix


def snapshots() -> list[str]:
    for dest in (WORLD / "backups", WORLD / "deep/er/backups"):
        if dest.is_dir():
            return sorted(p.name for p in dest.iterdir() if not p.name.startswith("."))
    return []


def dest_folder() -> Path:
    deep = WORLD / "deep/er/backups"
    return deep if deep.is_dir() else WORLD / "backups"


clock_for_changes = [0]


def settle(path: Path) -> None:
    """Gives a file the check changed a time that is the same in every run."""
    clock_for_changes[0] += 1
    moment = (1_650_000_000 + clock_for_changes[0]) * 10**9 + 123_456_789
    os.utime(path, ns=(moment, moment))


def mutate(rng: random.Random) -> str:
    files = sorted(p for p in (WORLD / "src").rglob("*") if p.is_file() and not p.is_symlink())
    kind = rng.choice(["edit", "append", "chmod", "delete", "add", "touch", "same size"])
    if not files or kind == "add":
        root = rng.choice(sorted((WORLD / "src").iterdir()))
        write_file(rng, root / rng.choice(DIRS) / rng.choice(FILES + ["new.txt", "fresh one"]))
    else:
        path = rng.choice(files)
        if kind == "edit":
            write_file(rng, path)
        elif kind == "append":
            with path.open("ab") as handle:
                handle.write(b"more\n")
            settle(path)
        elif kind == "chmod":
            os.chmod(path, 0o600 if stat.S_IMODE(path.stat().st_mode) != 0o600 else 0o644)
        elif kind == "delete":
            path.unlink()
        elif kind == "touch":
            os.utime(path, ns=(10**18, 10**18))
        else:
            data = path.read_bytes()
            path.write_bytes(bytes(b ^ 1 for b in data))
            settle(path)
    for path in [*(WORLD / "src").rglob("*")]:
        os.lchown(path, NOBODY, NOBODY)
    return f"changed the sources ({kind})"


def tamper(rng: random.Random, kind: str) -> str:
    names = snapshots()
    if not names:
        return "nothing to tamper with"
    latest = kind == "manifest" or rng.random() < 0.7
    root = dest_folder() / (names[-1] if latest else rng.choice(names))
    inside = sorted(p for p in root.rglob("*") if p.is_file() and p.name != "MANIFEST" or p.is_symlink())
    if kind == "add" or not inside:
        target = root / rng.choice(sorted(p.name for p in root.iterdir() if p.is_dir()) or ["x"]) / "stray"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("stray\n")
        settle(target)
    elif kind == "write":
        victim = rng.choice(inside)
        if victim.is_symlink():
            victim.unlink()
            victim.symlink_to("elsewhere")
        else:
            victim.write_bytes(b"tampered\n")
            settle(victim)
    elif kind == "delete":
        rng.choice(inside).unlink()
    else:
        manifest = root / "MANIFEST"
        if manifest.exists():
            manifest.write_bytes(manifest.read_bytes().rstrip(b"\n"))
    for path in [root, *root.rglob("*")]:
        os.lchown(path, NOBODY, NOBODY)
    return f"tampered with a snapshot ({kind})"


def restore_args(rng: random.Random, number: int) -> list[str]:
    names = snapshots()
    name = rng.choice(names) if names and rng.random() < 0.9 else "2020-01-01T000000"
    inside = []
    if names and (dest_folder() / name).is_dir():
        root = dest_folder() / name
        inside = sorted(str(p.relative_to(root)) for p in root.rglob("*"))
    path = rng.choice(inside) if inside and rng.random() < 0.75 else rng.choice(
        ["../x", "/etc", "MANIFEST", "nope", ".", "docs/../docs", "", "./docs"])
    target = rng.choice([f"{WORLD}/out/r{number}", f"out/n{number}/deep", f"r{number}", "bk.conf", f"{WORLD}/src"])
    return ["restore", name, path, target]


def plan(rng: random.Random, prefix: list[str], env: dict[str, str]):
    """Yields each step of a scenario: a bk command and its environment, or a change."""
    clock = 1_735_689_600 + rng.randint(0, 600) * 86_400
    if rng.random() < 0.15:
        # A snapshot a day across New Year: 29 December 2025 starts the
        # first ISO week of 2026.
        clock = 1_766_966_400
        for _ in range(6):
            yield prefix + ["snapshot"], {**env, "BK_NOW": now_text(clock)}
            clock += 86_400
        yield prefix + ["list"], env
    for number in range(rng.randint(*STEPS)):
        roll = rng.random()
        if roll < 0.35:
            clock += rng.choice([0, -3600, 1800, 5 * 3600, 86_400, 3 * 86_400, 8 * 86_400, 20 * 86_400, 40 * 86_400])
            yield prefix + ["snapshot"], {**env, "BK_NOW": now_text(clock)}
        elif roll < 0.53:
            yield "mutate", None
        elif roll < 0.58:
            kind = rng.choice(["write", "delete", "add", "manifest"])
            yield "tamper", kind
            # A manifest cut short is read the way bash reads it, or not.
            if kind == "manifest" or rng.random() < 0.5:
                yield prefix + ["verify"], env
        elif roll < 0.65:
            yield prefix + ["list"], env
        elif roll < 0.71:
            yield prefix + ["prune", "--dry-run"], env
        elif roll < 0.76:
            yield prefix + ["prune"], env
        elif roll < 0.84:
            names = snapshots()
            pick = [rng.choice(names)] if names and rng.random() < 0.5 else rng.choice([[], ["2020-01-01T000000"], ["../x"]])
            yield prefix + ["verify", *pick], env
        elif roll < 0.92:
            yield prefix + restore_args(rng, number), env
        elif roll < 0.97:
            names = snapshots() or ["2020-01-01T000000"]
            pair = [rng.choice(names), rng.choice(names + ["2099-01-01T000000"])]
            yield prefix + ["diff", *pair], env
        else:
            odd = rng.choice([
                (prefix + ["snapshot"], env),
                (prefix + ["snapshot"], {**env, "BK_NOW": "yesterday"}),
                (prefix + ["snapshot"], {**env, "BK_NOW": "2026-02-30 10:00:00"}),
                (prefix, env), (prefix + ["prune", "--force"], env), (prefix + ["backup"], env),
                (["-c"], env), (["-c", "missing.conf", "list"], env), (["list"], {}),
            ])
            yield odd


def now_text(clock: int) -> str:
    import time

    return time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(clock))


def play(seed: int, command: list[str], path: str, before_start: Callable[[], None] | None):
    """Runs one scenario with one tool, yielding what each step did."""
    rng, env, prefix = setup(seed)
    yield ("start", tree())
    for args, step_env in plan(rng, prefix, env):
        if args == "mutate":
            yield (mutate(rng), tree())
        elif args == "tamper":
            yield (tamper(rng, step_env), tree())
        else:
            result = run_tool(command, args, {"PATH": path, **step_env}, before_start)
            yield ((args, step_env.get("BK_NOW"), *result), tree())


BASH = ["bash", str(REFERENCE / "bk" / "bk")]
FULL_PATH = "/usr/local/bin:/usr/bin:/bin"
seeds = list(range(1000, 1000 + SCENARIOS))
expected = {seed: list(play(seed, BASH, FULL_PATH, None)) for seed in seeds}
for seed, steps in expected.items():
    for (step, _) in steps:
        # The bash tool's own messages all start with "bk: ". Anything else
        # would be a message from a program it ran, which a port cannot match.
        if isinstance(step, tuple) and any(line and not line.startswith("bk: ") for line in step[4].splitlines()):
            fail(f"the reference wrote a message not its own in scenario {seed}: {step}")

# From here no other program can be run by the user nobody, so the port
# has to do the work itself rather than call bash or the old scripts.
for folder in ("/usr/bin", "/usr/sbin", "/usr/local/sbin"):
    for entry in os.scandir(folder):
        if entry.is_file(follow_symlinks=False):
            os.chmod(entry.path, stat.S_IMODE(entry.stat(follow_symlinks=False).st_mode) & ~0o001)

PYTHON = ["/usr/local/bin/python3", str(PORT / "bk.py")]
for seed in seeds:
    for number, (want, found) in enumerate(zip(expected[seed], play(seed, PYTHON, "/usr/local/bin", forbid_new_processes))):
        if want != found:
            differ = sorted(set(want[1]) ^ set(found[1]))[:4]
            fail(f"scenario {seed}, step {number}: bash gave\n{want[0]}\nand bk.py gave\n{found[0]}"
                 + (f"\nthe files differ: {differ}" if want[0] == found[0] else ""))
