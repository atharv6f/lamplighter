#!/bin/bash
set -eu
cd /app
python3 - <<'END'
from pathlib import Path

path = Path("backoff.py")
text = path.read_text()
old = '''    for attempt in range(attempts):
        sleep(base_delay * 2**attempt)
        try:
            return action()
        except TemporaryError:
            if attempt == attempts - 1:
                raise
'''
new = '''    for attempt in range(attempts):
        try:
            return action()
        except TemporaryError:
            if attempt == attempts - 1:
                raise
        sleep(base_delay * 2**attempt)
'''
assert text.count(old) == 1
path.write_text(text.replace(old, new))
END
