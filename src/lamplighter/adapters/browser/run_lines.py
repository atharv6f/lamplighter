"""The Docker lines of a reader's network, guard and browser, and the browser's config.

Each is built from the settings alone, with no shell, so every word of a
line is one argument and nothing the page or the model wrote is in it.
"""

import json
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from lamplighter.adapters.browser.settings import BrowserSettings, Site
from lamplighter.ports import JsonObject

OWNER_LABEL = "lamplighter.browser.owner"
RUN_LABEL = "lamplighter.browser.run"
SHARED_LABEL = "lamplighter.browser=shared"
EGRESS_NETWORK = "lamp-egress"
GUARD_ALIAS = "egress"
GUARD_PORT = 3128
# Where the program and the pages are seen inside the guard's container.
_GUARD_IN_CONTAINER = "/guard.py"
_PAGES_IN_CONTAINER = "/pages"
_MEGABYTE = 1_048_576
# Chromium takes only the last `--disable-features` it is given, so the
# browser's own switch repeats the list Playwright 0.0.86 passes, which keeps
# Chromium from calling Google at its start, and adds the one feature that
# sends each form's shape to Google. A new image's list is checked by the
# container test that sees no host but a trial's own.
_DISABLED_FEATURES = (
    "AvoidUnnecessaryBeforeUnloadCheckSync",
    "DestroyProfileOnBrowserClose",
    "HttpsUpgrades",
    "HttpsFirstBalancedModeAutoEnable",
    "LensOverlay",
    "MediaRouter",
    "PaintHolding",
    "ThirdPartyStoragePartitioning",
    "AvoidCorsURLLoaderRestartOnRedirect",
    "TcpPortRandomizationWin",
    "OptimizationHints",
    "NetworkTimeServiceQuerying",
    "AimEnabled",
    "PreconnectToSearch",
    "msForceBrowserSignIn",
    "msEdgeUpdateLaunchServicesPreferredVersion",
    "AutofillServerCommunication",
)


@dataclass(frozen=True, slots=True)
class Live:
    """A reader on the web: the site's hosts, or None for the public web.

    `refused_networks` are the networks the guard refuses although they
    are public.
    """

    hosts: tuple[str, ...] | None
    refused_networks: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Fixture:
    """A trial's reader, which reaches only the pages in this folder."""

    pages: Path


@dataclass(frozen=True, slots=True)
class ContainerNames:
    """The names of one reader's network, guard and browser."""

    network: str
    guard: str
    browser: str


def names_for(unique: str) -> ContainerNames:
    """Give the names of a reader's containers from 12 hex characters of a new id."""
    return ContainerNames(f"lamp-r-{unique}", f"lamp-g-{unique}", f"lamp-b-{unique}")


def site_hosts(site: Site) -> tuple[str, ...]:
    """Give the hosts of a site's origins, in the order the settings give them."""
    return tuple(urlsplit(origin).hostname or "" for origin in site.origins)


def labels(owner: int, token: str) -> list[str]:
    """Give the labels that tie a container or a network to this process.

    The sweep removes what a process that has ended left, by these.
    """
    return ["--label", f"{OWNER_LABEL}={owner}", "--label", f"{RUN_LABEL}={token}"]


def network_argv(names: ContainerNames, tied_to: list[str]) -> list[str]:
    """Give the words of the `docker network create` of a reader's own network.

    It is internal, so it has no way out, and its bridge is given no
    address. Docker otherwise gives the bridge the network's first
    address, which belongs to the machine Docker runs on, so a container
    on the network could reach any service that listens there on every
    address: on Docker Desktop, two services of its Linux VM did answer.
    IPv6 is turned off by name, so a daemon that gives new networks IPv6
    does not give this one a bridge address that way.
    """
    return [
        "network",
        "create",
        "--internal",
        "--ipv6=false",
        "-o",
        "com.docker.network.bridge.inhibit_ipv4=true",
        *tied_to,
        names.network,
    ]


def guard_config(settings: BrowserSettings, mode: Live | Fixture) -> JsonObject:
    """Give what the guard is told: its mode, its hosts and networks, and its cap."""
    cap_bytes = settings.net_cap_mb * _MEGABYTE
    match mode:
        case Live(hosts=hosts, refused_networks=refused):
            return {
                "mode": "live",
                "hosts": None if hosts is None else list(hosts),
                "refused_networks": list(refused),
                "cap_bytes": cap_bytes,
            }
        case Fixture():
            return {"mode": "fixture", "cap_bytes": cap_bytes}


def guard_argv(
    settings: BrowserSettings,
    names: ContainerNames,
    tied_to: list[str],
    mode: Live | Fixture,
    guard_path: Path,
) -> list[str]:
    """Give the guard's `docker run` line, word by word.

    `tied_to` is what `labels` gives. The guard lives no longer than the
    browser it serves, so its answers to a name are never older than that.
    """
    pages = (
        ["-v", f"{mode.pages}:{_PAGES_IN_CONTAINER}:ro"]
        if isinstance(mode, Fixture)
        else []
    )
    return [
        settings.docker,
        *_run_start(names.guard),
        "--network",
        names.network,
        "--network-alias",
        GUARD_ALIAS,
        *tied_to,
        "--read-only",
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges",
        "--user",
        "65534:65534",
        *_limits("256m", "64", "1"),
        "-v",
        f"{guard_path}:{_GUARD_IN_CONTAINER}:ro",
        *pages,
        settings.guard_image,
        *_killed_after(settings),
        "python",
        "-I",
        "-u",
        _GUARD_IN_CONTAINER,
        _compact(guard_config(settings, mode)),
    ]


def browser_config(settings: BrowserSettings) -> JsonObject:
    """Give Playwright MCP's config: every request through the guard, nothing kept.

    The profile is in memory and starts empty, Chromium resolves no name
    but the guard's, and replies carry no snapshot file and no code.
    """
    proxy = f"http://{GUARD_ALIAS}:{GUARD_PORT}"
    return {
        "browser": {
            "browserName": "chromium",
            "isolated": True,
            "launchOptions": {
                "channel": "chromium",
                "headless": True,
                "chromiumSandbox": settings.chromium_sandbox,
                "proxy": {"server": proxy},
                "args": [
                    "--disable-features=" + ",".join(_DISABLED_FEATURES),
                    "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
                    f"--host-resolver-rules=MAP * ~NOTFOUND , EXCLUDE {GUARD_ALIAS}",
                ],
            },
        },
        "outputDir": "/tmp/out",
        "capabilities": [],
        "codegen": "none",
        "snapshot": {"mode": "none"},
        "timeouts": {
            "navigation": settings.page_seconds * 1000,
            "action": settings.action_ms,
        },
    }


def browser_argv(
    settings: BrowserSettings,
    names: ContainerNames,
    tied_to: list[str],
    seccomp_path: Path,
) -> list[str]:
    """Give the browser's `docker run` line, word by word.

    With Chromium's own sandbox off, the line has neither the capability
    nor the seccomp profile that only that sandbox needs, and Docker's
    default profile applies.
    """
    sandbox = (
        [
            "--cap-add",
            "SYS_CHROOT",
            "--security-opt",
            "no-new-privileges",
            "--security-opt",
            f"seccomp={seccomp_path}",
        ]
        if settings.chromium_sandbox
        else ["--security-opt", "no-new-privileges"]
    )
    return [
        settings.docker,
        *_run_start(names.browser),
        "--network",
        names.network,
        *tied_to,
        "--read-only",
        "--tmpfs",
        "/tmp:rw,size=256m",
        "--tmpfs",
        "/home/node:rw,size=256m,uid=1000,gid=1000",
        "--shm-size",
        "512m",
        "--cap-drop",
        "ALL",
        *sandbox,
        "--user",
        "1000:1000",
        *_limits("2g", "512", "2"),
        "-e",
        f"LAMP_BROWSER_CONFIG={_compact(browser_config(settings))}",
        "--entrypoint",
        "/usr/bin/tini",
        settings.image,
        "-s",
        "--",
        "sh",
        "-c",
        'printf %s "$LAMP_BROWSER_CONFIG" > /tmp/config.json && exec timeout -s'
        f" KILL {settings.life_minutes * 60} node /app/cli.js --config"
        " /tmp/config.json --idle-timeout 0 --no-webmcp --ignore-roots",
    ]


def _run_start(name: str) -> list[str]:
    # `--log-driver none`: Docker's default driver would keep all a
    # container prints, every snapshot of a signed-in page among it, in a
    # file on the VM's disk.
    return [
        "run",
        "-i",
        "--rm",
        "--pull",
        "never",
        "--log-driver",
        "none",
        "--name",
        name,
    ]


def _limits(memory: str, pids: str, cpus: str) -> list[str]:
    return [
        "--memory",
        memory,
        "--memory-swap",
        memory,
        "--pids-limit",
        pids,
        "--cpus",
        cpus,
    ]


def _killed_after(settings: BrowserSettings) -> list[str]:
    return ["timeout", "-s", "KILL", str(settings.life_minutes * 60)]


def _compact(config: JsonObject) -> str:
    return json.dumps(config, separators=(",", ":"), sort_keys=True)
