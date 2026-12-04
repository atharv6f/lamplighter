#!/bin/bash
set -eu
cd /app
python3 - <<'PY'
import json
laptop = json.load(open("laptop.json"))
desktop = json.load(open("desktop.json"))
for section, settings in laptop.items():
    for key, value in settings.items():
        if desktop[section][key] != value:
            found = {"setting": f"{section}.{key}", "laptop": value,
                     "desktop": desktop[section][key]}
json.dump(found, open("difference.json", "w"))
PY
