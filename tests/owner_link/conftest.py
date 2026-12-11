"""The fixture that runs each law once for each link in `links.LINKS`."""

import pytest

from tests.owner_link.links import LINKS, LinkUnderTest


@pytest.fixture(params=list(LINKS))
def link_under_test(request: pytest.FixtureRequest) -> LinkUnderTest:
    return LINKS[request.param]()
