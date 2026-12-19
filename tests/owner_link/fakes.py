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
from tests.owner_link.fake_connectors import connectors_calls
from tests.owner_link.fake_developer import developer_calls
from tests.owner_link.fake_experiments import experiments_calls
from tests.owner_link.fake_improvement import improvement_calls
from tests.owner_link.fake_jobs import jobs_calls
from tests.owner_link.fake_protections import protections_calls
from tests.owner_link.fake_repos import repos_calls
from tests.owner_link.fake_reruns import reruns_calls
from tests.owner_link.fake_self_tests import self_tests_calls
from tests.owner_link.fake_sites import sites_calls

if TYPE_CHECKING:
    # Only for the type: the fake imports this list.
    from tests.owner_link.fake import FakeService, Handler

type FakeCalls = Callable[["FakeService"], Mapping[str, "Handler"]]

FAKE_CALLS: tuple[FakeCalls, ...] = (
    audit_calls,
    checks_calls,
    connectors_calls,
    developer_calls,
    experiments_calls,
    improvement_calls,
    jobs_calls,
    protections_calls,
    repos_calls,
    reruns_calls,
    self_tests_calls,
    sites_calls,
)
