set -ux
built=mac/build/installed/Lamplighter.app
app=/Applications/Lamplighter.app
ditto "$built" "$app"
front="$app/Contents/Helpers/lamplighter"
plain="$app/Contents/Helpers/lamplighter-python"
state="$HOME/Library/Application Support/Lamplighter"
log="$HOME/Library/Logs/Lamplighter"
label=io.github.atharv6f.lamplighter.service
cat > /tmp/agent.plist <<P
<?xml version="1.0" encoding="UTF-8"?>
<plist version="1.0"><dict>
<key>Label</key><string>$label</string>
<key>ProgramArguments</key><array><string>$front</string><string>agent</string></array>
<key>RunAtLoad</key><true/>
<key>KeepAlive</key><dict><key>SuccessfulExit</key><false/></dict>
<key>ThrottleInterval</key><integer>10</integer>
<key>ExitTimeOut</key><integer>30</integer>
</dict></plist>
P
show() { ls -la "$state" "$HOME/.lamplighter"; tail -n 30 "$log"/*.log; head "$state"/[aft]*; }
up() { launchctl bootstrap "gui/$(id -u)" /tmp/agent.plist; sleep "$1"; "$front" service status --json; show; }
down() { launchctl bootout "gui/$(id -u)/$label"; sleep 3; }
echo ==== first start
up 15; down
echo ==== a new version that works
echo 8 > "$state/accepted"; up 15; down
echo ==== a new version that does not
echo 8 > "$state/accepted"; cp "$HOME/.lamplighter/state.db" /tmp/keep.db
mkdir "$HOME/.lamplighter/made-up"; printf 'not a store' > "$HOME/.lamplighter/state.db"
up 50; down
echo ==== going back
echo 9 > "$state/accepted"; echo 9 > "$state/before/made_from"; cp /tmp/keep.db "$state/before/store/state.db"
up 15; down
echo ==== the openers, as the settings of an app build them
cat > /tmp/openers.py <<'P'
import asyncio, io, struct, zlib
from lamplighter.app import main
from lamplighter.app.code_place import CODE
from lamplighter.app.config import load_config
from PIL import Image
config = load_config(CODE.settings_to_read())
print(CODE.root, config.protected)
picture = io.BytesIO(); Image.new("RGB", (40, 30), "red").save(picture, "PNG")
print("image", asyncio.run(main.image_preparer(config).prepare(picture.getvalue())))
import openpyxl
book = openpyxl.Workbook(); book.active["A1"] = 3; file = io.BytesIO(); book.save(file)
reader = main.workbook_reader(config)
print("workbook", [n for n in dir(reader) if n[0] != "_"])
print("workbook", str(asyncio.run(reader.read(file.getvalue())))[:300])
P
"$plain" /tmp/openers.py
echo ==== the walls
uv export -q --frozen --only-dev --no-emit-project > /tmp/dev.txt
uv pip install -q --target /tmp/dev -r /tmp/dev.txt
cat > /tmp/walls.py <<P
import sys
sys.path += ["$PWD", "/tmp/dev"]
import pytest
sys.exit(pytest.main(["-q", "--tb=line", "-m", "sandbox and not crash", "-p", "no:cacheprovider", "tests/test_opener_wall_mac.py", "tests/test_wall.py", "tests/test_server_wall_mac.py"]))
P
"$plain" /tmp/walls.py
codesign --verify --deep --strict "$app" && echo STILL SIGNED
