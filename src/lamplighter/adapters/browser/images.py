"""Fetches the browser's and the guard's images by their digests."""

from lamplighter.adapters.browser.docker_runner import DockerRunner
from lamplighter.adapters.browser.settings import BrowserSettings
from lamplighter.ports import Failure

SOURCE = "ToolProvider/browser"


async def pull_images(
    docker: DockerRunner, settings: BrowserSettings
) -> Failure | None:
    """Pull the browser's image, then the guard's, and stop at the first that fails.

    Each is named by its digest, so what is pulled is exactly what the
    settings name, and a reader's start never pulls: it runs with
    `--pull never`.
    """
    for image in (settings.image, settings.guard_image):
        pulled = await docker.run(["pull", "--quiet", image])
        if not pulled.ok:
            # Docker's own last line says why, such as a daemon not running.
            said = (pulled.error or pulled.output).strip().splitlines()
            why = said[-1] if said else "docker gave no reason"
            return Failure(
                kind="unavailable",
                effect="none",
                message=f"Docker could not pull {image}: {why}",
                source=SOURCE,
            )
    return None
