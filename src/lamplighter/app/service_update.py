"""`service update`: bring the clone your service runs from to the newest code."""

from dataclasses import dataclass
from pathlib import Path

from lamplighter.adapters.drive import replace_flushed
from lamplighter.app.service_commands import (
    MAIN_SETTINGS,
    Mac,
    installed_clone,
    ran_well,
    refused,
    restart,
    said_failed,
)

# A pull and a sync may fetch from the network, so they get longer.
GIT_S = 120.0
SYNC_S = 600.0
# A check of the settings starts Python on the new code, slow the first time.
CHECK_S = 120.0
_SYNC = ["uv", "sync", "--frozen"]
# The updated code's own check of the settings file in the folder it runs in.
_CHECK = ["uv", "run", "--frozen", "lamplighter", "service", "check"]
# How `git status --porcelain` shows your settings file edited, staged or not.
_EDITED = {f"{letters} {MAIN_SETTINGS}" for letters in (" M", "M ", "MM")}
# Where an update keeps the three forms of your settings it joins, inside
# git's own folder so they are not changes of the clone. Yours stays there
# until the next update, in case the joined file cannot be written back.
_JOIN_FOLDER = "lamplighter-settings-join"


@dataclass(frozen=True, slots=True)
class _Settings:
    # Your own file, as read and as copied to git's folder, and the joined one.
    yours: str
    copy: Path
    joined: str


def update(mac: Mac) -> int:
    """Pull the clone your service runs from, sync its packages, and restart it.

    The clone is the one the service's plist starts it in, which may not be
    the clone this command runs from: the app runs it from the clone it was
    built from. Only your instance updates: the trial shares your clone, so
    a pull for it would change the code your service runs too.

    Your settings file is tracked in the clone and holds your own lines, so
    an edit of it does not stop the update: its lines are joined with the
    new version's file, as `_pull_keeping_settings` does. Any other change
    in the clone stops the update before anything changes. The new code
    must sync its packages and load the settings before the restart; when
    it does not, the clone goes back to the commit the service runs, with
    your own file.
    """
    if mac.instance != "main":
        return refused(
            mac,
            "not_this_instance",
            "The trial shares your clone. Update it with your own settings,"
            " then restart the trial.",
        )
    clone = installed_clone(mac.home, mac.clone)
    if isinstance(clone, str):
        return refused(mac, "plist_unreadable", clone)
    changes = _changes_of_yours(mac, clone)
    if changes is None:
        return 1
    # The commit the service runs, to go back to if the new code fails.
    before = _answer(mac, clone, ["git", "rev-parse", "HEAD"])
    if before is None:
        return 1
    settings: _Settings | None = None
    if changes:
        settings = _pull_keeping_settings(mac, clone)
        pulled = settings is not None
    else:
        pulled = ran_well(mac, ["git", "pull", "--ff-only"], clone, GIT_S)
    if not pulled:
        return 1
    # New code without its packages, or that cannot load your settings,
    # must not be in the clone when the service next starts.
    if not ran_well(mac, _SYNC, clone, SYNC_S) or not _loads_settings(mac, clone):
        _go_back(mac, clone, before.strip(), settings)
        return 1
    mac.out.write(f"Updated the clone at {clone}.\n")
    return restart(mac)


def _changes_of_yours(mac: Mac, clone: Path) -> str | None:
    # The clone's changes, when your settings file is the only one changed.
    changes = _answer(mac, clone, ["git", "status", "--porcelain"])
    if changes is None:
        return None
    others = [entry[3:] for entry in changes.splitlines() if entry not in _EDITED]
    if others:
        refused(
            mac,
            "clone_changed",
            f"The clone at {clone} has changed files besides your settings, so it"
            f" was not updated: {', '.join(others)}. Commit them or put them aside,"
            " then update again.",
        )
        return None
    return changes


def _loads_settings(mac: Mac, clone: Path) -> bool:
    # The new code reads the settings before the service restarts on them,
    # since a service that cannot start is worse than one still running
    # the version it started with.
    ran = mac.run(_CHECK, clone, CHECK_S)
    if ran.status == 0:
        return True
    lines = ran.output.strip().splitlines()
    if ran.status is None or not lines:
        said_failed(mac, _CHECK, ran, CHECK_S)
        return False
    refused(
        mac,
        "settings_do_not_load",
        f"The new version does not load your settings in {clone / MAIN_SETTINGS},"
        " so the service was not restarted and the clone goes back to the"
        f" version it runs. It said: {lines[-1]}",
    )
    return False


def _go_back(mac: Mac, clone: Path, before: str, settings: _Settings | None) -> None:
    # The running service is safe on the old code only until its next start,
    # after a crash or a reboot, which would run whatever the clone holds.
    # So the clone goes back to the commit it was on, with your own file.
    back = ran_well(
        mac, ["git", "checkout", "HEAD", "--", MAIN_SETTINGS], clone, GIT_S
    ) and ran_well(mac, ["git", "reset", "--keep", before], clone, GIT_S)
    if back and settings is not None:
        back = _wrote_settings(mac, clone, settings.yours, settings.copy)
    if back and ran_well(mac, _SYNC, clone, SYNC_S):
        mac.out.write(
            f"The clone at {clone} is back on the version your service runs.\n"
        )


def _pull_keeping_settings(mac: Mac, clone: Path) -> _Settings | None:
    # Your lines are joined with the new version's file before the clone
    # moves, so a clash stops the update with nothing changed. The clone then
    # moves with the file as committed, since a fast-forward will not replace
    # a file with changes, and the joined file is written over it.
    if not ran_well(mac, ["git", "fetch"], clone, GIT_S):
        return None
    target = _answer(mac, clone, ["git", "rev-parse", "@{upstream}"])
    folder = _answer(mac, clone, ["git", "rev-parse", "--git-path", _JOIN_FOLDER])
    if target is None or folder is None:
        return None
    settings = _joined_settings(mac, clone, clone / folder.strip(), target.strip())
    if settings is None:
        return None
    moved = ran_well(
        mac, ["git", "checkout", "HEAD", "--", MAIN_SETTINGS], clone, GIT_S
    ) and ran_well(mac, ["git", "merge", "--ff-only", target.strip()], clone, GIT_S)
    # When the clone did not move, your own file goes back as it was.
    kept = settings.joined if moved else settings.yours
    written = _wrote_settings(mac, clone, kept, settings.copy)
    return settings if written and moved else None


def _joined_settings(
    mac: Mac, clone: Path, folder: Path, target: str
) -> _Settings | None:
    # Git joins files, not text, so the three forms are written to `folder`
    # first: yours, the one your clone is on, and the target's.
    before = _answer(mac, clone, ["git", "show", f"HEAD:{MAIN_SETTINGS}"])
    new = _answer(mac, clone, ["git", "show", f"{target}:{MAIN_SETTINGS}"])
    if before is None or new is None:
        return None
    forms = [folder / name for name in ("yours.toml", "before.toml", "new.toml")]
    try:
        # Yours is read last, right before the clone changes, so an edit made
        # while the new version was fetched is the one kept.
        yours = (clone / MAIN_SETTINGS).read_text(encoding="utf-8")
        folder.mkdir(exist_ok=True)
        for form, text in zip(forms, (yours, before, new), strict=True):
            replace_flushed(form, text.encode())
    except OSError as error:
        refused(
            mac,
            "write_failed",
            f"Your settings could not be copied to {folder}: {error.strerror}.",
        )
        return None
    line = ["git", "merge-file", "-p", *(str(form) for form in forms)]
    joined = mac.run(line, clone, GIT_S)
    if joined.status == 0:
        return _Settings(yours, forms[0], joined.output)
    # Git gives the count of clashes, at most 127, or 255 when it failed.
    if joined.status is not None and joined.status < 128:
        refused(
            mac,
            "settings_clash",
            f"Your settings in {clone / MAIN_SETTINGS} and the new version's"
            " change the same lines, so the clone was not updated. Make those"
            f" lines of yours match the new version's, kept at {forms[2]}, then"
            " update again and set them back.",
        )
        return None
    said_failed(mac, line, joined, GIT_S)
    return None


def _wrote_settings(mac: Mac, clone: Path, text: str, yours: Path) -> bool:
    try:
        replace_flushed(clone / MAIN_SETTINGS, text.encode())
    except OSError as error:
        refused(
            mac,
            "write_failed",
            f"Your settings could not be written to {clone / MAIN_SETTINGS}:"
            f" {error.strerror}. Your own file is kept at {yours}.",
        )
        return False
    return True


def _answer(mac: Mac, clone: Path, line: list[str]) -> str | None:
    # The output of a git line run in the clone, or None when it failed.
    ran = mac.run(line, clone, GIT_S)
    if ran.status == 0:
        return ran.output
    said_failed(mac, line, ran, GIT_S)
    return None
