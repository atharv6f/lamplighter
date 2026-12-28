"""The port for asking a service in a separate process whether it is up."""

from typing import Protocol

from lamplighter.ports.failure import Failure

# How long a model on this Mac may take to say that it is up. A Mac that
# builds an app beside it can need seconds for what takes milliseconds when
# it is quiet, and a model called down for that costs you your message.
MODEL_HEALTH_SECONDS = 15.0


class HealthCheck(Protocol):
    """A service in a separate process, asked whether it is up.

    Callers can rely on this:

    - `health` changes nothing. It answers within two seconds, and for a
      model on this Mac within `MODEL_HEALTH_SECONDS`. A program that is
      gone refuses the call, and is told as soon as it does: only one that
      is there and slow takes that long. A caller that can't wait stops it.
    - None means the service is up and ready for a call now.
    - A Failure means it is not. Its kind is `fatal` for a port held by
      another program or a service that answers as another one, and
      `unavailable` for every other answer: refused, still starting, too
      slow, or any status but the one expected.
    - An expected failure is never raised.
    """

    async def health(self) -> Failure | None:
        """Say whether the service is up."""
        ...
