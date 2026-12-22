"""What a test gives in place of your GitHub connection's token."""

from collections.abc import Awaitable, Callable

from lamplighter.ports import Failure, Secret

NOT_CONNECTED = Failure(
    kind="needs_user",
    effect="none",
    message="Connect GitHub on the Connections page first.",
    source="test",
)


def signed_in(value: str) -> Callable[[], Awaitable[Secret | Failure]]:
    """Give a connection whose token is `value`."""
    return gives(Secret("github", value))


async def signed_out() -> Secret | Failure:
    """Give what a GitHub that was never connected gives."""
    return NOT_CONNECTED


def gives(answer: Secret | Failure) -> Callable[[], Awaitable[Secret | Failure]]:
    """Give a connection that answers `answer` each time."""

    async def token() -> Secret | Failure:
        return answer

    return token


async def no_fetch(repo: str) -> Failure:
    """Stand in for the fetch of a workspace whose repositories are all folders."""
    raise AssertionError(f"nothing of {repo} is fetched")
