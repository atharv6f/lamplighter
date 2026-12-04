"""bk, ported from bash: snapshots of folders, hard-linking what did not change."""

import calendar
import fnmatch
import hashlib
import os
import re
import shutil
import sys
from datetime import date, datetime

USAGE = ("usage: bk [-c CONFIG] snapshot | list | prune [--dry-run] | verify [NAME] "
         "| restore NAME PATH TARGET | diff OLD NEW")
STAMP = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{6}")
# bash's [:space:] in the C.UTF-8 locale, for ASCII text.
SPACE = " \t\n\v\f\r"


class Stop(Exception):
    def __init__(self, code):
        self.code = code


def die(message, code=1):
    sys.stderr.write(f"bk: {message}\n")
    raise Stop(code)


def warn(message):
    sys.stderr.write(f"bk: {message}\n")


class Config:
    def __init__(self):
        self.sources, self.excludes, self.dest = [], [], ""
        self.keep = {"keep_daily": 7, "keep_weekly": 4, "keep_monthly": 12}


def read_config(file):
    if not os.path.isfile(file):
        die(f"config not found: {file}", 2)
    config = Config()
    with open(file, "rb") as handle:
        raw = handle.read()
    lines = raw.split(b"\n")
    if lines and lines[-1] == b"":
        lines.pop()
    for number, line in enumerate(lines, 1):
        line = os.fsdecode(line).strip(SPACE)
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            die(f"config line {number}: no '='", 2)
        key, value = line.split("=", 1)
        key, value = key.strip(SPACE), value.strip(SPACE)
        if key == "source":
            config.sources.append(value)
        elif key == "dest":
            config.dest = value
        elif key == "exclude":
            config.excludes.append(value)
        elif key in config.keep:
            if not re.fullmatch(r"[0-9]{1,6}", value):
                die(f"config line {number}: {key} is not a whole number", 2)
            config.keep[key] = int(value)
        else:
            die(f"config line {number}: unknown key '{key}'", 2)
    check_config(config)
    return config


def check_config(config):
    if not config.dest:
        die("config has no dest", 2)
    if not config.sources:
        die("config has no source", 2)
    named = set()
    for i, given in enumerate(config.sources):
        source = given
        while source.endswith("/") and source != "/":
            source = source[:-1]
        if not os.path.isdir(source):
            die(f"source not found: {given}", 2)
        name = source.rsplit("/", 1)[-1]
        if name == "MANIFEST":
            die("a source cannot be named MANIFEST", 2)
        if name in named:
            die(f"two sources named {name}", 2)
        named.add(name)
        config.sources[i] = source


def glob_match(name, pattern):
    """bash's [[ name == pattern ]]: *, ? and [...] with ! or ^ to negate."""
    return re.fullmatch(glob_regex(pattern), name, re.S) is not None


def glob_regex(pattern):
    out, i = [], 0
    while i < len(pattern):
        c = pattern[i]
        if c == "*":
            out.append(".*")
        elif c == "?":
            out.append(".")
        elif c == "\\" and i + 1 < len(pattern):
            i += 1
            out.append(re.escape(pattern[i]))
        elif c == "[":
            end, body = bracket(pattern, i)
            if end is None:
                out.append(re.escape(c))
            else:
                out.append(body)
                i = end
        else:
            out.append(re.escape(c))
        i += 1
    return "".join(out)


CLASSES = {"digit": "0-9", "alpha": "a-zA-Z", "upper": "A-Z", "lower": "a-z",
           "alnum": "a-zA-Z0-9", "space": " \\t\\n\\r\\f\\v", "punct": re.escape("!\"#$%&'()*+,-./:;<=>?@[\\]^_`{|}~")}


def bracket(pattern, start):
    """The regex for a bracket expression at START, and where it ends."""
    i = start + 1
    negate = False
    if i < len(pattern) and pattern[i] in "!^":
        negate, i = True, i + 1
    parts = []
    first = True
    while i < len(pattern):
        c = pattern[i]
        if c == "]" and not first:
            body = "".join(parts)
            return i, f"[{'^' if negate else ''}{body}]"
        first = False
        if c == "[" and pattern.startswith("[:", i):
            close = pattern.find(":]", i + 2)
            if close != -1 and pattern[i + 2:close] in CLASSES:
                parts.append(CLASSES[pattern[i + 2:close]])
                i = close + 2
                continue
        if c == "\\" and i + 1 < len(pattern):
            i += 1
            c = pattern[i]
        if i + 2 < len(pattern) and pattern[i + 1] == "-" and pattern[i + 2] != "]":
            parts.append(f"{re.escape(c)}-{re.escape(pattern[i + 2])}")
            i += 3
            continue
        parts.append(re.escape(c))
        i += 1
    return None, None


def is_excluded(path, config):
    parts = [part for part in path.split("/")]
    # bash's read -a drops empty fields at the end only; names have none.
    for pattern in config.excludes:
        if "/" in pattern:
            if glob_match(path, pattern):
                return True
        elif any(glob_match(part, pattern) for part in parts):
            return True
    return False


def walk_files(top):
    """Every file and link below TOP, as paths relative to it."""
    found = []
    for folder, dirs, files in os.walk(top):
        for entry in dirs + files:
            full = os.path.join(folder, entry)
            if os.path.islink(full) or (entry in files and os.path.isfile(full)):
                found.append(os.path.relpath(full, top))
    return found


def files_of(source, config):
    chosen = []
    for relative in walk_files(source):
        if "\n" in relative:
            warn(f"left out a name with a line break in {source}")
            continue
        if not is_excluded(relative, config):
            chosen.append(relative)
    return sorted(chosen, key=os.fsencode)


def snapshot_stamp():
    now = os.environ.get("BK_NOW", "")
    if not now:
        die("BK_NOW is not set", 2)
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2}", now):
        die(f"BK_NOW is not YYYY-MM-DD HH:MM:SS: {now}", 2)
    try:
        when = datetime.strptime(now, "%Y-%m-%d %H:%M:%S")
    except ValueError:
        die(f"BK_NOW is not a real time: {now}", 2)
    return when.strftime("%Y-%m-%dT%H%M%S")


def is_snapshot(name, config):
    path = os.path.join(config.dest, name)
    return bool(STAMP.fullmatch(name)) and os.path.isdir(path) and not os.path.islink(path)


def snapshot_names(config):
    if not os.path.isdir(config.dest):
        return []
    names = [n for n in os.listdir(config.dest) if not n.startswith(".") and is_snapshot(n, config)]
    return sorted(names)


def fingerprint(path):
    if os.path.islink(path):
        return "L" + hashlib.sha256(os.fsencode(os.readlink(path))).hexdigest()
    with open(path, "rb") as handle:
        return hashlib.sha256(handle.read()).hexdigest()


def paths_in(root):
    found = []
    for relative in walk_files(root):
        if "/" in relative:
            found.append(relative)
    return sorted(found, key=os.fsencode)


def write_manifest(root):
    lines = [f"{fingerprint(os.path.join(root, p))}  {p}\n" for p in paths_in(root)]
    with open(os.path.join(root, "MANIFEST"), "wb") as handle:
        handle.write(os.fsencode("".join(lines)))


def read_manifest(name, config):
    path = os.path.join(config.dest, name, "MANIFEST")
    if not os.path.isfile(path):
        die(f"{name} has no MANIFEST", 1)
    listed = {}
    with open(path, "rb") as handle:
        data = os.fsdecode(handle.read())
    # bash's read loop never sees a last line with no line break after it.
    for line in data.split("\n")[:-1]:
        listed[line.split("  ", 1)[1] if "  " in line else line] = line.split("  ", 1)[0]
    return listed


def same_file(a, b):
    if (os.stat(a).st_mode & 0o7777) != (os.stat(b).st_mode & 0o7777):
        return False
    with open(a, "rb") as one, open(b, "rb") as two:
        return one.read() == two.read()


def take_snapshot(config):
    stamp = snapshot_stamp()
    os.makedirs(config.dest, exist_ok=True)
    names = snapshot_names(config)
    latest = names[-1] if names else ""
    if stamp == latest:
        die(f"snapshot {stamp} already exists", 3)
    if latest and not stamp > latest:
        die(f"snapshot {stamp} is older than {latest}", 3)
    partial = os.path.join(config.dest, f".partial-{stamp}")
    if os.path.isdir(partial) and not os.path.islink(partial):
        shutil.rmtree(partial)
    elif os.path.lexists(partial):
        os.unlink(partial)
    os.mkdir(partial)
    files = copied = linked = size = 0
    for source in config.sources:
        name = source.rsplit("/", 1)[-1]
        for relative in files_of(source, config):
            src = f"{source}/{relative}"
            to = f"{partial}/{name}/{relative}"
            previous = f"{config.dest}/{latest}/{name}/{relative}"
            os.makedirs(to.rsplit("/", 1)[0], exist_ok=True)
            files += 1
            if os.path.islink(src):
                os.symlink(os.readlink(src), to)
                copied += 1
            elif latest and os.path.isfile(previous) and not os.path.islink(previous) and same_file(src, previous):
                os.link(previous, to)
                linked += 1
            else:
                shutil.copy2(src, to)
                copied += 1
                size += os.stat(src).st_size
    write_manifest(partial)
    os.rename(partial, os.path.join(config.dest, stamp))
    print(f"snapshot {stamp}: {files} files, {copied} copied, {linked} linked, {size} bytes copied")


def iso_week(name):
    year, week, _ = date(int(name[0:4]), int(name[5:7]), int(name[8:10])).isocalendar()
    return f"{year}-W{week:02d}"


def keep_reasons(names, config):
    reasons = {}
    seen = {"day": set(), "week": set(), "month": set()}
    counts = {"day": 0, "week": 0, "month": 0}
    limits = {"day": (config.keep["keep_daily"], "daily"), "week": (config.keep["keep_weekly"], "weekly"),
              "month": (config.keep["keep_monthly"], "monthly")}
    for i in range(len(names) - 1, -1, -1):
        name = names[i]
        keys = {"day": name[:10], "week": iso_week(name), "month": name[:7]}
        why = ["latest"] if i == len(names) - 1 else []
        for period in ("day", "week", "month"):
            if keys[period] not in seen[period]:
                seen[period].add(keys[period])
                limit, label = limits[period]
                if counts[period] < limit:
                    why.append(label)
                    counts[period] += 1
        reasons[name] = ",".join(why)
    return reasons


def list_snapshots(config):
    names = snapshot_names(config)
    if not names:
        print("no snapshots")
        return
    reasons = keep_reasons(names, config)
    for name in names:
        manifest = os.path.join(config.dest, name, "MANIFEST")
        if os.path.isfile(manifest):
            with open(manifest, "rb") as handle:
                count = str(handle.read().count(b"\n"))
        else:
            count = "?"
        print(f"{name}  {count} files  {reasons[name] or '-'}")


def prune_snapshots(config, dry_run):
    names = snapshot_names(config)
    if not names:
        print("no snapshots")
        return
    reasons = keep_reasons(names, config)
    for name in names:
        if reasons[name]:
            print(f"keep {name} ({reasons[name]})")
        elif dry_run:
            print(f"would remove {name}")
        else:
            shutil.rmtree(os.path.join(config.dest, name))
            print(f"removed {name}")


def verify_snapshot(config, name):
    if not name:
        names = snapshot_names(config)
        if not names:
            die("no snapshots", 1)
        name = names[-1]
    if not is_snapshot(name, config):
        die(f"no snapshot {name}", 2)
    root = os.path.join(config.dest, name)
    listed = read_manifest(name, config)
    problems = 0
    for path in sorted(set(listed) | set(paths_in(root)), key=os.fsencode):
        full = os.path.join(root, path)
        if path not in listed:
            print(f"extra {path}")
        elif not os.path.lexists(full):
            print(f"missing {path}")
        elif fingerprint(full) != listed[path]:
            print(f"changed {path}")
        else:
            continue
        problems += 1
    if problems == 0:
        print(f"ok {name}")
    else:
        print(f"{name}: {problems} problems")
        raise Stop(1)


def restore_path(config, name, path, target):
    if not is_snapshot(name, config):
        die(f"no snapshot {name}", 2)
    wrapped = f"/{path}/"
    if not path or path.startswith("/") or "/../" in wrapped or "/./" in wrapped:
        die(f"bad path: {path}", 2)
    root = os.path.join(config.dest, name)
    full = f"{root}/{path}"
    if path == "MANIFEST" or not os.path.lexists(full):
        die(f"nothing at {path} in {name}", 2)
    if os.path.lexists(target):
        die(f"{target} already exists", 2)
    parent = os.path.dirname(target.rstrip("/")) or "."
    os.makedirs(parent, exist_ok=True)
    if os.path.isdir(full) and not os.path.islink(full):
        shutil.copytree(full, target, symlinks=True)
        count = len(walk_files(target))
    else:
        if os.path.islink(full):
            os.symlink(os.readlink(full), target)
            os.utime(target, ns=(os.lstat(full).st_atime_ns, os.lstat(full).st_mtime_ns), follow_symlinks=False)
        else:
            shutil.copy2(full, target)
        count = 1
    print(f"restored {count} files to {target}")


def compare_snapshots(config, old, new):
    if not is_snapshot(old, config):
        die(f"no snapshot {old}", 2)
    if not is_snapshot(new, config):
        die(f"no snapshot {new}", 2)
    before = read_manifest(old, config)
    after = read_manifest(new, config)
    changes = 0
    for path in sorted(set(before) | set(after), key=os.fsencode):
        if path not in before:
            print(f"+ {path}")
        elif path not in after:
            print(f"- {path}")
        elif before[path] != after[path]:
            print(f"~ {path}")
        else:
            continue
        changes += 1
    print(f"{changes} changes")


def run(args):
    config_file = os.environ.get("BK_CONFIG", "")
    if args[:1] == ["-c"]:
        if len(args) < 2:
            die(USAGE, 2)
        config_file, args = args[1], args[2:]
    if not args:
        die(USAGE, 2)
    command, args = args[0], args[1:]
    if not config_file:
        die("no config: use -c CONFIG or set BK_CONFIG", 2)
    config = read_config(config_file)
    if command == "snapshot" and not args:
        take_snapshot(config)
    elif command == "list" and not args:
        list_snapshots(config)
    elif command == "prune" and args in ([], ["--dry-run"]):
        prune_snapshots(config, bool(args))
    elif command == "verify" and len(args) <= 1:
        verify_snapshot(config, args[0] if args else "")
    elif command == "restore" and len(args) == 3:
        restore_path(config, *args)
    elif command == "diff" and len(args) == 2:
        compare_snapshots(config, *args)
    else:
        die(USAGE, 2)


def main():
    try:
        run(sys.argv[1:])
    except Stop as stop:
        sys.stdout.flush()
        sys.exit(stop.code)


if __name__ == "__main__":
    main()
