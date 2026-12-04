"""The guard's and the browser's Docker lines, word by word, as designed."""

import dataclasses
import hashlib
import json
import shlex
from pathlib import Path

import pytest

from lamplighter.adapters.browser.run_lines import (
    ContainerNames,
    Fixture,
    Live,
    browser_argv,
    browser_config,
    guard_argv,
    guard_config,
    labels,
    names_for,
    site_hosts,
)
from lamplighter.adapters.browser.settings import BrowserSettings, Site

SETTINGS = BrowserSettings(
    image="made-up/browser@sha256:" + "a" * 64,
    guard_image="made-up/guard@sha256:" + "b" * 64,
    result_cap_chars=12_000,
    page_seconds=30,
    action_ms=5_000,
    life_minutes=60,
    net_cap_mb=200,
    restarts=2,
    chromium_sandbox=True,
    docker="/usr/local/bin/docker",
    node="/opt/made-up/bin/node",
    refused_networks=("203.0.113.7/32",),
    sites=(),
)
NAMES = names_for("0123456789ab")
TIED = labels(4242, "cdef01234567")
GUARD = Path("/made-up/checkout/egress_guard.py")
SECCOMP = Path("/made-up/checkout/seccomp.json")
# The design's run lines, with the made-up values put in their holes.
GUARD_LINE = """/usr/local/bin/docker run -i --rm --pull never --log-driver none
  --name lamp-g-0123456789ab
  --network lamp-r-0123456789ab --network-alias egress
  --label lamplighter.browser.owner=4242 --label lamplighter.browser.run=cdef01234567
  --read-only --cap-drop ALL --security-opt no-new-privileges
  --user 65534:65534 --memory 256m --memory-swap 256m --pids-limit 64 --cpus 1
  -v /made-up/checkout/egress_guard.py:/guard.py:ro
  {pages}
  made-up/guard@sha256:{b} timeout -s KILL 3600 python -I -u /guard.py {config}"""
BROWSER_LINE = """/usr/local/bin/docker run -i --rm --pull never --log-driver none
  --name lamp-b-0123456789ab
  --network lamp-r-0123456789ab
  --label lamplighter.browser.owner=4242 --label lamplighter.browser.run=cdef01234567
  --read-only --tmpfs /tmp:rw,size=256m
  --tmpfs /home/node:rw,size=256m,uid=1000,gid=1000
  --shm-size 512m --cap-drop ALL {sandbox}
  --user 1000:1000 --memory 2g --memory-swap 2g --pids-limit 512 --cpus 2
  -e LAMP_BROWSER_CONFIG={config}
  --entrypoint /usr/bin/tini made-up/browser@sha256:{a} -s --
  sh -c 'printf %s "$LAMP_BROWSER_CONFIG" > /tmp/config.json && exec timeout -s KILL
  3600 node /app/cli.js --config /tmp/config.json --idle-timeout 0 --no-webmcp
  --ignore-roots'"""
WITH_SANDBOX = (
    "--cap-add SYS_CHROOT --security-opt no-new-privileges"
    " --security-opt seccomp=/made-up/checkout/seccomp.json"
)
# Docker's default profile, as the moby/profiles repository held it, by
# the SHA-256 of its bytes.
DEFAULT_PROFILE_SHA256 = (
    "3320527d4568265ac97a077609b1bfd4cfd0d789eeb9239b7e094b1526675406"
)
PROFILE = Path(__file__).parents[1] / "src/lamplighter/adapters/browser/seccomp.json"


def words(line: str, **holes: str) -> list[str]:
    filled = line.replace("{a}", "a" * 64).replace("{b}", "b" * 64)
    for name, value in holes.items():
        filled = filled.replace("{" + name + "}", value)
    # The browser's sh -c text is one word that the line breaks over two
    # lines, so its breaks are put back as the spaces they stand for.
    return shlex.split(
        filled.replace("KILL\n  3600", "KILL 3600").replace(
            "--no-webmcp\n  --ignore-roots", "--no-webmcp --ignore-roots"
        )
    )


def compact(config: object) -> str:
    return shlex.quote(json.dumps(config, separators=(",", ":"), sort_keys=True))


def test_the_names_and_the_labels_are_the_designs() -> None:
    assert (
        ContainerNames(
            "lamp-r-0123456789ab", "lamp-g-0123456789ab", "lamp-b-0123456789ab"
        )
        == NAMES
    )
    assert TIED == [
        "--label",
        "lamplighter.browser.owner=4242",
        "--label",
        "lamplighter.browser.run=cdef01234567",
    ]


def test_the_guards_line_on_the_web() -> None:
    mode = Live(hosts=None, refused_networks=("203.0.113.7/32",))
    config = {
        "mode": "live",
        "hosts": None,
        "refused_networks": ["203.0.113.7/32"],
        "cap_bytes": 200 * 1_048_576,
    }
    assert guard_config(SETTINGS, mode) == config
    expected = words(GUARD_LINE, pages="", config=compact(config))
    assert guard_argv(SETTINGS, NAMES, TIED, mode, GUARD) == expected


def test_the_guards_line_for_a_site_names_its_hosts() -> None:
    site = Site("shop", ("https://shop.example", "https://cdn.shop.example"), False)
    mode = Live(hosts=site_hosts(site), refused_networks=())
    assert guard_config(SETTINGS, mode)["hosts"] == ["shop.example", "cdn.shop.example"]


def test_the_guards_line_for_a_trial_mounts_its_pages() -> None:
    mode = Fixture(Path("/made-up/task/pages"))
    config = {"mode": "fixture", "cap_bytes": 200 * 1_048_576}
    assert guard_config(SETTINGS, mode) == config
    expected = words(
        GUARD_LINE, pages="-v /made-up/task/pages:/pages:ro", config=compact(config)
    )
    assert guard_argv(SETTINGS, NAMES, TIED, mode, GUARD) == expected


@pytest.mark.parametrize("sandbox", [True, False])
def test_the_browsers_line_with_and_without_chromiums_sandbox(sandbox: bool) -> None:
    settings = dataclasses.replace(SETTINGS, chromium_sandbox=sandbox)
    config = browser_config(settings)
    held = WITH_SANDBOX if sandbox else "--security-opt no-new-privileges"
    expected = words(BROWSER_LINE, sandbox=held, config=compact(config))
    assert browser_argv(settings, NAMES, TIED, SECCOMP) == expected


@pytest.mark.parametrize("sandbox", [True, False])
def test_the_browsers_config_is_the_designs(sandbox: bool) -> None:
    settings = dataclasses.replace(SETTINGS, chromium_sandbox=sandbox)
    assert browser_config(settings) == {
        "browser": {
            "browserName": "chromium",
            "isolated": True,
            "launchOptions": {
                "channel": "chromium",
                "headless": True,
                "chromiumSandbox": sandbox,
                "proxy": {"server": "http://egress:3128"},
                "args": [
                    "--disable-features=AvoidUnnecessaryBeforeUnloadCheckSync,"
                    "DestroyProfileOnBrowserClose,HttpsUpgrades,"
                    "HttpsFirstBalancedModeAutoEnable,LensOverlay,MediaRouter,"
                    "PaintHolding,ThirdPartyStoragePartitioning,"
                    "AvoidCorsURLLoaderRestartOnRedirect,TcpPortRandomizationWin,"
                    "OptimizationHints,NetworkTimeServiceQuerying,AimEnabled,"
                    "PreconnectToSearch,msForceBrowserSignIn,"
                    "msEdgeUpdateLaunchServicesPreferredVersion,"
                    "AutofillServerCommunication",
                    "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
                    "--host-resolver-rules=MAP * ~NOTFOUND , EXCLUDE egress",
                ],
            },
        },
        "outputDir": "/tmp/out",
        "capabilities": [],
        "codegen": "none",
        "snapshot": {"mode": "none"},
        "timeouts": {"navigation": 30_000, "action": 5_000},
    }


def test_the_life_and_the_timeouts_follow_the_settings() -> None:
    settings = dataclasses.replace(
        SETTINGS, life_minutes=5, page_seconds=120, action_ms=500
    )
    line = browser_argv(settings, NAMES, TIED, SECCOMP)
    assert "exec timeout -s KILL 300 node" in line[-1]
    guard = guard_argv(settings, NAMES, TIED, Fixture(Path("/p")), GUARD)
    assert guard[guard.index("timeout") : guard.index("timeout") + 4] == [
        "timeout",
        "-s",
        "KILL",
        "300",
    ]
    assert browser_config(settings)["timeouts"] == {
        "navigation": 120_000,
        "action": 500,
    }


def test_the_profile_is_dockers_default_and_one_rule_for_chromium() -> None:
    text = PROFILE.read_text()
    rule = (
        ',\n\t\t{\n\t\t\t"names": [\n\t\t\t\t"clone",\n\t\t\t\t"unshare",\n'
        '\t\t\t\t"setns"\n\t\t\t],\n\t\t\t"action": "SCMP_ACT_ALLOW",\n'
        '\t\t\t"comment": "Chromium makes user, PID and network namespaces for its'
        ' renderer sandbox"\n\t\t}'
    )
    assert text.count(rule) == 1
    default = text.replace(rule, "")
    assert hashlib.sha256(default.encode()).hexdigest() == DEFAULT_PROFILE_SHA256
    added = json.loads(text)["syscalls"][-1]
    assert added["names"] == ["clone", "unshare", "setns"]
    assert "args" not in added and "includes" not in added
