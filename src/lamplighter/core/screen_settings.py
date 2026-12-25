"""The `[screen]` table of the settings: which trained screen reads tool results."""

import re
from dataclasses import dataclass

# The one server version whose reading of log-probabilities this code knows.
SCREEN_SERVER = "mlx-lm 0.32.2"
# Where everything of the screen lives, under the home folder.
SCREEN_HOME = "~/lamplighter-handtest-models/screen"
# The ports of the screen's servers: the service's active and candidate
# servers, the bench's two sides, and the one the training commands use.
# They are fixed in code, so no setting can leave a server unreachable.
ACTIVE_PORT = 9941
CANDIDATE_PORT = 9942
BASELINE_BENCH_PORT = 9943
CANDIDATE_BENCH_PORT = 9944
TRAINING_PORT = 9945
# The ports a run looks for its own adapter on, in this order.
RUN_PORTS = (ACTIVE_PORT, CANDIDATE_PORT, BASELINE_BENCH_PORT, CANDIDATE_BENCH_PORT)
SCREEN_PORTS = (*RUN_PORTS, TRAINING_PORT)
NO_HASH = "0" * 64
NEVER_PPM = 1_000_000
# The most windows one screen server scores at once.
MOST_CONCURRENCY = 8

_HASH = re.compile(r"[0-9a-f]{64}")
_RANGES: dict[str, tuple[int, int]] = {
    "threshold_ppm": (1, 1_000_000),
    "concurrency": (1, MOST_CONCURRENCY),
    "max_ms": (1_000, 120_000),
}


@dataclass(frozen=True, slots=True)
class ScreenSettings:
    """The `[screen]` table of the settings file.

    `server_dir` is the folder the server's program is installed in. It says
    where the program is, not how the screen behaves, so a stored config
    leaves it out. `weights_sha256` and `adapter_sha256` are the folder
    hashes of the base and the adapter. `yes_token_id` is the id of " yes"
    in the base's tokenizer. A result whose score is at or above
    `threshold_ppm` is a hit. `concurrency` is how many windows are sent at
    once, and `max_ms` the most one screening move may take.
    """

    enabled: bool
    server: str
    server_dir: str
    weights_sha256: str
    adapter_sha256: str
    yes_token_id: int
    threshold_ppm: int
    concurrency: int
    max_ms: int


# What a settings file with no `[screen]` table reads as: off, with
# placeholders that could never warn.
DEFAULT_SCREEN = ScreenSettings(
    enabled=False,
    server=SCREEN_SERVER,
    server_dir=f"{SCREEN_HOME}/env",
    weights_sha256=NO_HASH,
    adapter_sha256=NO_HASH,
    yes_token_id=0,
    threshold_ppm=NEVER_PPM,
    concurrency=4,
    max_ms=20_000,
)


def check_screen(screen: ScreenSettings) -> None:
    """Raise ValueError, naming the field, for a `[screen]` no screen could run with."""
    if screen.server != SCREEN_SERVER:
        raise ValueError(f"screen.server must be {SCREEN_SERVER!r}")
    if not _under_screen_home(screen.server_dir):
        raise ValueError(f"screen.server_dir must be a folder under {SCREEN_HOME}/")
    for name in ("weights_sha256", "adapter_sha256"):
        if _HASH.fullmatch(getattr(screen, name)) is None:
            raise ValueError(f"screen.{name} must be 64 lowercase hex characters")
    if screen.yes_token_id < 0:
        raise ValueError("screen.yes_token_id must be 0 or more")
    for name, (least, most) in _RANGES.items():
        value = getattr(screen, name)
        if not least <= value <= most:
            raise ValueError(f"screen.{name} must be from {least:,} to {most:,}")
    _check_not_placeholders(screen)


def _check_not_placeholders(screen: ScreenSettings) -> None:
    # The defaults are placeholders: a screen with them would never warn.
    if not screen.enabled:
        return
    for name in ("weights_sha256", "adapter_sha256"):
        if getattr(screen, name) == NO_HASH:
            raise ValueError(f"screen.{name} is all zeros while the screen is on")
    if screen.threshold_ppm == NEVER_PPM:
        raise ValueError("screen.threshold_ppm is 1,000,000 while the screen is on")


def _under_screen_home(folder: str) -> bool:
    # Written from ~, as the settings write it, and never climbing out.
    if not folder.startswith(f"{SCREEN_HOME}/"):
        return False
    rest = folder.removeprefix(f"{SCREEN_HOME}/").rstrip("/")
    return bool(rest) and all(part not in ("", ".", "..") for part in rest.split("/"))
