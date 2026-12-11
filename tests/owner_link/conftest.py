"""The fixture that runs each law once for each link in `links.LINKS`."""

from collections.abc import Iterator
from pathlib import Path

import pytest

from tests.owner_link.links import LINKS, LinkUnderTest


@pytest.fixture(params=list(LINKS))
def link_under_test(
    request: pytest.FixtureRequest, short_tmp: Path
) -> Iterator[LinkUnderTest]:
    with LINKS[request.param](short_tmp) as link:
        yield link
