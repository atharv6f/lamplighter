"""Runs the measurement's service with every built capability offered at its link.

    uv run python -m scripts.measure.own_service_built SETTINGS LOGS

It is `own_service`, but its owner link offers each capability that is
built, not only those whose needs are built too. So a measurement can
reach a capability that waits on another to be listed, such as the
memory test, which waits on the sessions.
"""

import subprocess

from lamplighter.app import service
from lamplighter.app.link import built_capabilities
from scripts.measure import own_service
from scripts.measure.own_settings import Own


def start_built_service(own: Own) -> subprocess.Popen[bytes]:
    """Start the service with every built capability offered."""
    return own_service.start_service(own, "scripts.measure.own_service_built")


def main() -> int:
    """Run the service on the settings named, offering every built capability."""
    # The service asks for the list once, as it builds its link.
    service.listed_capabilities = built_capabilities
    return own_service.main()


if __name__ == "__main__":
    raise SystemExit(main())
