"""The Python that goes into the app, and how it is fetched.

It is from the python-build-standalone project, whose copies run from any
folder. `uv` installs the same project's builds.
"""

import hashlib
import tarfile
import urllib.request
from pathlib import Path
from urllib.parse import quote

VERSION = "3.13.14"
RELEASE = "20260718"
# From the SHA256SUMS file of that release, read on 2 January 2027.
SHA256 = "06469835e1b0f73bcdb6c498a1d60ce579cc43a980754490a6f1e30062f43850"
_NAME = f"cpython-{VERSION}+{RELEASE}-aarch64-apple-darwin-install_only_stripped.tar.gz"
_FROM = "https://github.com/astral-sh/python-build-standalone/releases/download"
_SECONDS = 120


def fetched_python(cache: Path, into: Path) -> Path:
    """Unpack the Python into `into`, and give its folder.

    The archive is kept in `cache`, and is checked each time it is used.
    Raises ValueError for an archive with other bytes than ours.
    """
    archive = cache / _NAME
    if not archive.is_file():
        cache.mkdir(parents=True, exist_ok=True)
        url = f"{_FROM}/{RELEASE}/{quote(_NAME)}"
        with urllib.request.urlopen(url, timeout=_SECONDS) as answer:
            archive.write_bytes(answer.read())
    found = hashlib.sha256(archive.read_bytes()).hexdigest()
    if found != SHA256:
        archive.unlink()
        raise ValueError(f"{_NAME} has other bytes than the ones named here: {found}")
    with tarfile.open(archive) as packed:
        packed.extractall(into, filter="data")
    return into / "python"
