"""The git the tests run, and the made-up author and dates of their commits."""

import os
import shutil

GIT = shutil.which("git") or "/usr/bin/git"
UV = shutil.which("uv") or "/opt/homebrew/bin/uv"
# The made-up commits' author and dates, so a source is the same each time.
MADE_UP = {
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_CONFIG_GLOBAL": "/dev/null",
    "GIT_AUTHOR_NAME": "Sam Example",
    "GIT_AUTHOR_EMAIL": "sam@example.invalid",
    "GIT_COMMITTER_NAME": "Sam Example",
    "GIT_COMMITTER_EMAIL": "sam@example.invalid",
    "GIT_AUTHOR_DATE": "@1764400000 +0000",
    "GIT_COMMITTER_DATE": "@1764400000 +0000",
    "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
}
