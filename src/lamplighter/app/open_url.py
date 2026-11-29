"""Opens a web address in your browser, for a sign-in."""

import subprocess


def open_in_browser(url: str) -> None:
    """Open `url` with macOS's `open`, passed as one argument with no shell between."""
    # The address is printed too, so a browser that does not open costs
    # nothing but a copy and paste.
    subprocess.run(
        ["/usr/bin/open", url],
        check=False,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
