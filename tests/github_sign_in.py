"""What a test gives in place of your GitHub connection's token."""

from collections.abc import Awaitable, Callable, Mapping

from lamplighter.ports import Failure, Secret

NOT_CONNECTED = Failure(
    kind="needs_user",
    effect="none",
    message="Connect GitHub on the Connections page first.",
    source="test",
)


def signed_in(value: str) -> Callable[[str], Awaitable[Secret | Failure]]:
    """Give a connection whose token is `value`."""
    return gives(Secret("github", value))


async def signed_out(repo: str) -> Secret | Failure:
    """Give what a GitHub that was never connected gives."""
    return NOT_CONNECTED


def gives(answer: Secret | Failure) -> Callable[[str], Awaitable[Secret | Failure]]:
    """Give a connection that answers `answer` each time."""

    async def token(repo: str) -> Secret | Failure:
        return answer

    return token


def fetched_with_no_account(
    fetch: Callable[[str], Awaitable[str | Failure]],
) -> Callable[[str], Awaitable[Mapping[str, str] | Failure]]:
    """Give a workspace's fetch from a remote's, with no account to keep."""

    async def fetched(repo: str) -> Mapping[str, str] | Failure:
        base = await fetch(repo)
        return base if isinstance(base, Failure) else {}

    return fetched


async def no_fetch(repo: str) -> Failure:
    """Stand in for the fetch of a workspace whose repositories are all folders."""
    raise AssertionError(f"nothing of {repo} is fetched")
