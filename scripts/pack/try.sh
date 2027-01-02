set -ux
app=mac/build/installed/Lamplighter.app
front="$PWD/$app/Contents/Helpers/lamplighter"
plain="$PWD/$app/Contents/Helpers/lamplighter-python"
csrutil status; sw_vers
du -sh "$app"; ls "$app/Contents/Frameworks" | wc -l
ditto -c -k --keepParent "$app" /tmp/app.zip; ls -la /tmp/app.zip
codesign -dvv "$plain"; codesign --verify --deep --strict --verbose=2 "$app"
time "$front" service status --json
time "$front" service status --json
"$plain" -c 'import sys,sqlite3,ssl,lxml.etree,PIL._imaging,PIL._webp,PIL._avif,PIL._imagingft,PIL._imagingcms,cryptography.hazmat.bindings._rust,google._upb._message,pypdfium2,ironcalc; print(sqlite3.sqlite_version, ssl.OPENSSL_VERSION, sys.prefix)'
"$plain" -c 'import httpx; print(httpx.get("https://www.apple.com").status_code)'
uv export -q --frozen --only-dev --no-emit-project > /tmp/dev.txt
uv pip install -q --target /tmp/dev -r /tmp/dev.txt
cat > /tmp/walls.py <<P
import sys
sys.path[1:1] = []
sys.path += ["$PWD", "/tmp/dev"]
import pytest
sys.exit(pytest.main(["-q", "-m", "sandbox and not crash", "-p", "no:cacheprovider", "tests/test_opener_wall_mac.py", "tests/test_wall.py", "tests/test_server_wall_mac.py"]))
P
"$plain" /tmp/walls.py
codesign --verify --deep --strict "$app" && echo STILL SIGNED
