"""The refusal a client gets when its program is not the service's version."""

from lamplighter.app.config import Instance, command_of


def other_version(instance: Instance) -> str:
    """Give the refusal of a client whose program is not the service's version.

    The trial shares your clone, so it is updated with your settings and
    then restarted with its own.
    """
    said = "The service runs a different version of this program."
    if instance == "main":
        return f"{said} Run lamplighter service update, or stop the service."
    restart = f"{command_of(instance)} service restart"
    return f"{said} Run lamplighter service update, then {restart}."
