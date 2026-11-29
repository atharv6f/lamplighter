"""Reads and checks the `[browser]` section and its sites, and gives its record."""

import dataclasses
import ipaddress
import re
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from lamplighter.adapters.browser import BrowserSettings, Site
from lamplighter.ports import JsonObject, JsonValue

# What describes this Mac and its network: where a run happens, not how it
# behaves, so a record leaves them out, as it leaves out the tool folders.
_PLACE = ("docker", "node", "refused_networks")
_RANGES = {
    "result_cap_chars": (2_000, 30_000),
    "page_seconds": (5, 120),
    "action_ms": (500, 30_000),
    "life_minutes": (5, 720),
    "net_cap_mb": (10, 2_000),
    "restarts": (0, 5),
}
_BEHAVIOUR = ("image", "guard_image", *_RANGES, "chromium_sandbox")
# A name, an optional tag, and the digest, which is what pins the image.
# Narrower than Docker's names on purpose: no registry port and no `__`,
# which no image this harness pulls has.
_IMAGE = re.compile(
    r"[a-z0-9]+(?:[._/-][a-z0-9]+)*(?::[A-Za-z0-9_][A-Za-z0-9_.-]{0,127})?"
    r"@sha256:[0-9a-f]{64}"
)
_SITE_NAME = re.compile(r"[a-z][a-z0-9_]{0,31}")
_LABEL = re.compile(r"[a-z0-9-]{1,63}")
# A CIDR network's prefix: a whole number from 0 to 32, with no leading 0.
_PREFIX = re.compile(r"[0-9]|[12][0-9]|3[0-2]")
_MOST_SITES = 20
_MOST_ORIGINS = 20
_MOST_NETWORKS = 50
_MOST_HOST_CHARS = 253


@dataclass(frozen=True, slots=True)
class BrowserPlace:
    """Where the browser's programs are on this Mac, and the networks its guard refuses.

    None of it is in a record, as the tools' folders are not.
    """

    docker: str
    node: str
    refused_networks: tuple[str, ...]


def read_browser(table: object) -> BrowserSettings:
    """Give the section of the settings file, or raise ValueError naming a problem."""
    section = _section(table, (*_BEHAVIOUR, *_PLACE), ())
    return with_place(_behaviour(section), read_browser_place(section))


def read_browser_behaviour(table: object) -> BrowserSettings:
    """Give the section as a record holds it, with no place: raise ValueError if wrong.

    Its place is empty until `with_place` fills it.
    """
    section = _section(table, _BEHAVIOUR, _PLACE)
    taken = sorted(set(_PLACE) & set(section))
    if taken:
        raise ValueError(
            f"browser.{taken[0]} says where a run happens, not how it behaves"
        )
    return _behaviour(section)


def read_browser_place(table: object) -> BrowserPlace:
    """Give where the browser's programs are, and nothing of how it behaves.

    Raises ValueError for a missing or wrong one of the three. The rest of
    the section is your draft, which a run of the config in use never reads.
    """
    if not isinstance(table, dict):
        raise ValueError("browser: the section must be a table")
    section = cast(dict[str, object], table)
    for key in _PLACE:
        if key not in section:
            raise ValueError(f"browser.{key} is missing")
    return BrowserPlace(
        docker=_absolute(section, "docker"),
        node=_absolute(section, "node"),
        refused_networks=_networks(section),
    )


def with_place(settings: BrowserSettings, place: BrowserPlace) -> BrowserSettings:
    """Give the settings with this Mac's programs and refused networks."""
    return dataclasses.replace(
        settings,
        docker=place.docker,
        node=place.node,
        refused_networks=place.refused_networks,
    )


def browser_table(settings: BrowserSettings) -> JsonObject:
    """Give the section as the file writes it, less its place, for a record."""
    table: dict[str, JsonValue] = {name: getattr(settings, name) for name in _BEHAVIOUR}
    table["sites"] = {
        site.name: {"origins": list(site.origins), "signed_in": site.signed_in}
        for site in settings.sites
    }
    return table


def check_browser_cap(settings: BrowserSettings, output_cap_chars: int) -> None:
    """Raise ValueError when one browser result may be longer than any tool's."""
    if settings.result_cap_chars > output_cap_chars:
        raise ValueError(
            "browser.result_cap_chars must be at most tools.output_cap_chars:"
            f" {settings.result_cap_chars}"
        )


def _section(
    table: object, keys: tuple[str, ...], named_apart: tuple[str, ...]
) -> dict[str, object]:
    # `keys` must all be there. `named_apart` may be, for its caller to name.
    if not isinstance(table, dict):
        raise ValueError("browser: the section must be a table")
    section = cast(dict[str, object], table)
    for key in section:
        if key not in (*keys, *named_apart, "sites"):
            raise ValueError(f"browser: {key} is not a setting of this section")
    for key in keys:
        if key not in section:
            raise ValueError(f"browser.{key} is missing")
    return section


def _behaviour(section: dict[str, object]) -> BrowserSettings:
    sandbox = section["chromium_sandbox"]
    if not isinstance(sandbox, bool):
        raise ValueError("browser.chromium_sandbox must be true or false")
    return BrowserSettings(
        image=_image(section, "image"),
        guard_image=_image(section, "guard_image"),
        result_cap_chars=_count(section, "result_cap_chars"),
        page_seconds=_count(section, "page_seconds"),
        action_ms=_count(section, "action_ms"),
        life_minutes=_count(section, "life_minutes"),
        net_cap_mb=_count(section, "net_cap_mb"),
        restarts=_count(section, "restarts"),
        chromium_sandbox=sandbox,
        docker="",
        node="",
        refused_networks=(),
        sites=_sites(section.get("sites", {})),
    )


def _image(section: dict[str, object], name: str) -> str:
    value = section[name]
    if not isinstance(value, str) or _IMAGE.fullmatch(value) is None:
        raise ValueError(
            f"browser.{name} must be an image's name, @sha256: and 64 lowercase"
            " hex characters"
        )
    return value


def _count(section: dict[str, object], name: str) -> int:
    least, most = _RANGES[name]
    value = section[name]
    if type(value) is not int or not least <= value <= most:
        raise ValueError(
            f"browser.{name} must be a whole number from {least} to {most}"
        )
    return value


def _absolute(section: dict[str, object], name: str) -> str:
    value = section[name]
    if not isinstance(value, str) or not Path(value).is_absolute():
        raise ValueError(f"browser.{name} must be an absolute path")
    return value


def _networks(section: dict[str, object]) -> tuple[str, ...]:
    listed = section["refused_networks"]
    wrong = ValueError(
        f"browser.refused_networks must be at most {_MOST_NETWORKS} IPv4 networks"
        " in CIDR form, such as 203.0.113.7/32"
    )
    if not isinstance(listed, list):
        raise wrong
    networks = cast(list[object], listed)
    if len(networks) > _MOST_NETWORKS:
        raise wrong
    for network in networks:
        if not isinstance(network, str) or "/" not in network:
            raise wrong
        if _PREFIX.fullmatch(network.rpartition("/")[2]) is None:
            raise wrong
        try:
            ipaddress.IPv4Network(network, strict=True)
        except ValueError as error:
            raise wrong from error
    return tuple(cast(list[str], networks))


def _sites(table: object) -> tuple[Site, ...]:
    if not isinstance(table, dict):
        raise ValueError("browser.sites must be a table of sites")
    sites = cast(dict[str, object], table)
    if len(sites) > _MOST_SITES:
        raise ValueError(f"browser.sites may hold at most {_MOST_SITES} sites")
    # Sorted, so the same sites give the same record whatever their order.
    return tuple(_site(name, sites[name]) for name in sorted(sites))


def _site(name: str, table: object) -> Site:
    if _SITE_NAME.fullmatch(name) is None:
        raise ValueError(
            f"browser.sites: {name!r} must be a small letter, then up to 31 small"
            " letters, digits or _"
        )
    if not isinstance(table, dict):
        raise ValueError(f"browser.sites.{name} must be a table")
    site = cast(dict[str, object], table)
    for key in site:
        if key not in ("origins", "signed_in"):
            raise ValueError(f"browser.sites.{name}: {key} is not a setting of a site")
    signed_in = site.get("signed_in", False)
    if not isinstance(signed_in, bool):
        raise ValueError(f"browser.sites.{name}.signed_in must be true or false")
    return Site(name, _origins(name, site.get("origins")), signed_in)


def _origins(name: str, listed: object) -> tuple[str, ...]:
    setting = f"browser.sites.{name}.origins"
    if not isinstance(listed, list):
        raise ValueError(f"{setting} must be a list of 1 to {_MOST_ORIGINS} origins")
    origins = cast(list[object], listed)
    if not 1 <= len(origins) <= _MOST_ORIGINS or len(set(map(str, origins))) < len(
        origins
    ):
        raise ValueError(
            f"{setting} must be a list of 1 to {_MOST_ORIGINS} different origins"
        )
    for origin in origins:
        if not isinstance(origin, str) or not _is_origin(origin):
            raise ValueError(
                f"{setting}: {origin!r} must be https:// and a host name of small"
                " letters, digits, - and ., with no port, path or user, and not an"
                " IP address"
            )
    return tuple(cast(list[str], origins))


def _is_origin(origin: str) -> bool:
    scheme, _, host = origin.partition("://")
    if scheme != "https" or not 0 < len(host) <= _MOST_HOST_CHARS:
        return False
    labels = host.split(".")
    if not all(_LABEL.fullmatch(label) for label in labels):
        return False
    # The guard refuses a host as an IP address when its last label is all
    # digits, or when any label starts with 0x, as 2130706433 and 0x7f.1
    # are. A site's origin it would refuse could never be reached.
    if labels[-1].isdigit():
        return False
    return not any(label.startswith("0x") for label in labels)
