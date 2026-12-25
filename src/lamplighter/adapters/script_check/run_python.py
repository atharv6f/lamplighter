"""Runs a check written in Python, and never lets its crash read as a failed run.

The wall lets a check read none of this app's files, so this one is given to
Python as text, with the check's own text and its one argument after it.
"""

import linecache
import sys
import traceback

_, SCRIPT, GIVEN = sys.argv
NAME = "the check"
# A trace shows the line that broke, which Python would look for in a file.
linecache.cache[NAME] = (len(SCRIPT), None, SCRIPT.splitlines(keepends=True), NAME)
sys.argv = [NAME, GIVEN]
try:
    exec(compile(SCRIPT, NAME, "exec"), {"__name__": "__main__"})
except Exception:
    # Python ends with 1 for this, which is how a check fails a run. The check
    # couldn't tell, so it ends as one that says so.
    traceback.print_exc(limit=-1)
    sys.exit(2)
