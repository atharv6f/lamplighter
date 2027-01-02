"""Signs an app built from a checkout as the app it will replace is signed.

An update runs it in the new version's own folder, for that version knows what
the app it builds holds:

    uv run python -m scripts.pack.sign_like BUILT REPLACED
"""

import re
import subprocess
import sys
from pathlib import Path

from scripts.pack.mac_files import run, sign_built
from scripts.pack.signer import find_signer

_SIGNER = re.compile(r"^Authority=(.+)$", re.MULTILINE)


def signer_of(app: Path) -> str | None:
    """Give the name of the certificate that signed an app, or None without one."""
    line = ["codesign", "-dvv", str(app)]
    done = subprocess.run(line, capture_output=True, text=True, check=False)
    if done.returncode != 0:
        raise SystemExit(f"{' '.join(line)}\n{done.stderr}")
    # The first is the app's own. The rest vouch for it. codesign writes all this
    # where a program writes its errors.
    found = _SIGNER.search(done.stderr)
    return found[1] if found else None


def main(built: Path, replaced: Path) -> None:
    """Sign the built app with the replaced one's certificate, if it has one.

    Without one it stays as it was built, signed for this Mac alone.
    """
    name = signer_of(replaced)
    if name is not None:
        sign_built(built, find_signer(name, run))


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
