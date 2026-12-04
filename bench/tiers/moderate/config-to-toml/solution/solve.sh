#!/bin/bash
set -eu
cd /app
python3 - <<'PY'
import json
import re
from pathlib import Path


def value(text):
    # A comment starts at a # outside quotes.
    text = re.sub(r'\s+#[^"]*$', "", text).strip()
    if text.startswith('"'):
        return json.loads(text)
    if text in ("true", "false"):
        return text == "true"
    if re.fullmatch(r"-?\d+", text):
        return int(text)
    if re.fullmatch(r"-?\d+\.\d+", text):
        return float(text)
    return text


top, sections, section, key = {}, {}, None, None
for line in Path("app.yaml").read_text().splitlines():
    if not line.strip() or line.lstrip().startswith("#"):
        continue
    if not line.startswith(" "):
        name, _, rest = line.partition(":")
        if rest.strip():
            top[name] = value(rest)
        else:
            section = sections.setdefault(name, {})
    elif line.strip().startswith("- "):
        section[key].append(value(line.strip()[2:]))
    else:
        key, _, rest = line.strip().partition(":")
        section[key] = value(rest) if rest.strip() else []

dropped = ["log.rotate_ms", "server.legacy_mode", "ui.splash_screen"]
for path in dropped:
    name, key = path.split(".")
    del sections[name][key]
sections["server"]["address"] = sections["server"].pop("host")
sections = {("storage" if n == "cache" else n): s for n, s in sections.items()}
for settings in sections.values():
    for key in [k for k in settings if k.endswith("_ms")]:
        seconds = settings.pop(key) / 1000
        settings[key[:-3] + "_seconds"] = int(seconds) if seconds == int(seconds) else seconds
top["version"] = 3

def toml(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, list):
        return "[" + ", ".join(toml(i) for i in v) + "]"
    if isinstance(v, str):
        return json.dumps(v)
    return str(v)

out = [f"{k} = {toml(v)}" for k, v in top.items()]
for name, settings in sections.items():
    out += ["", f"[{name}]"] + [f"{k} = {toml(v)}" for k, v in settings.items()]
Path("app.toml").write_text("\n".join(out) + "\n")
Path("dropped.txt").write_text("\n".join(sorted(dropped)) + "\n")
PY
