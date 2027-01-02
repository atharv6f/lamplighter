"""The commands that work on the repository, so an installed app hasn't got them."""

NEEDS_CLONE = "This needs a copy of Lamplighter's code."
# A whole command, or one step of it. The app itself starts and stops its
# service, since macOS lets only an app do that for an agent inside it.
_CLONE_ONLY = frozenset(
    {
        ("audit", None),
        ("bench", None),
        ("loop", None),
        ("offers", None),
        ("screen", None),
        ("browser", "sign-in"),
        ("checks", "plant"),
        ("models", "bakeoff"),
        ("service", "install"),
        ("service", "start"),
        ("service", "stop"),
        ("service", "uninstall"),
        ("service", "update"),
        ("traces", "viewer"),
    }
)


def needs_clone(command: str, action: str | None) -> bool:
    """Say whether a command needs the repository beside the code it runs."""
    return not _CLONE_ONLY.isdisjoint({(command, None), (command, action)})
