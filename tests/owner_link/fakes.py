"""Each capability's calls on the fake service, one line each.

A capability adds its calls to the fake in its own `fake_<capability>.py`:
a function that takes the fake service, whose world it may read and move,
and gives a handler for each of its calls, reads and acts alike. It adds
one line here. The fake lists a capability once every call has one.
"""

from collections.abc import Callable, Mapping
from typing import TYPE_CHECKING

from tests.owner_link.fake_audit import audit_calls
from tests.owner_link.fake_checks import checks_calls
from tests.owner_link.fake_jobs import jobs_calls
from tests.owner_link.fake_repos import repos_calls

if TYPE_CHECKING:
    # Only for the type: the fake imports this list.
    from tests.owner_link.fake import FakeService, Handler

type FakeCalls = Callable[["FakeService"], Mapping[str, "Handler"]]

FAKE_CALLS: tuple[FakeCalls, ...] = (audit_calls, checks_calls, jobs_calls, repos_calls)
