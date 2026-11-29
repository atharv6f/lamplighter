"""The browser's settings: its images, its limits, its programs and its sites."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Site:
    """A site a reader may be started with.

    A reader started with it reaches its `origins` and nothing else. One
    that is `signed_in` gets the cookies and storage you saved when you
    signed in to it by hand, so it acts as you there.
    """

    name: str
    origins: tuple[str, ...]
    signed_in: bool


@dataclass(frozen=True, slots=True)
class BrowserSettings:
    """The `[browser]` section and its sites, as read and checked.

    `image` and `guard_image` name the browser's and the guard's images by
    digest. `result_cap_chars` is the most characters of one result,
    `page_seconds` how long a page may take to load, `action_ms` how long
    one click or typing may take, `life_minutes` how long one browser
    container lives, `net_cap_mb` the most the guard passes for one
    browser, and `restarts` the most times one reader's browser is started
    again. `chromium_sandbox` keeps Chromium's own sandbox on inside its
    container. `docker`, `node` and `refused_networks` describe this Mac
    and its network, so they say where a run happens, not how it behaves.
    """

    image: str
    guard_image: str
    result_cap_chars: int
    page_seconds: int
    action_ms: int
    life_minutes: int
    net_cap_mb: int
    restarts: int
    chromium_sandbox: bool
    docker: str
    node: str
    refused_networks: tuple[str, ...]
    sites: tuple[Site, ...]
