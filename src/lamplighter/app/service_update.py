"""`service update`: bring your service and the app to the newest code together."""

import json
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from lamplighter.adapters.drive import replace_flushed
from lamplighter.app.app_build import app_revision, built_app, next_app, put_in_place
from lamplighter.app.service_commands import (
    MAIN_SETTINGS,
    Mac,
    installed_clone,
    is_loaded,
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
# The file in git's folder that holds your lines while an update has them out
# of your settings file, so the next one can put them back if it was cut off.
_TAKEN_OUT = "lamplighter-settings-taken-out"
# Your settings file put back as the clone's commit has it.
_AS_COMMITTED = ["git", "checkout", "HEAD", "--", MAIN_SETTINGS]
# The file in git's folder that says an update began and did not end.
_UNFINISHED = "lamplighter-update-unfinished"


@dataclass(frozen=True, slots=True)
class _Settings:
    # Your own file, as read and as copied to git's folder, the joined one,
    # and where both are noted while neither is in your settings file.
    yours: str
    copy: Path
    joined: str
    note: Path


@dataclass(slots=True)
class _Clone:
    # A clone as the update found it: the commit it is on, and whether you
    # edited its settings file, whose joined form comes right before it moves.
    # `touched` says the update has begun to change it.
    folder: Path
    commit: str
    edited: bool
    yours: _Settings | None = None
    touched: bool = False


def update(mac: Mac, working: Callable[[], bool]) -> int:
    """Bring your service, and the app built on this Mac, to the newest code.

    The service runs from the clone its plist starts it in. The app runs
    this command from the clone it was built from, which may be another one.
    Both go to the same commit, so an app never talks to a service of
    another version for longer than this takes. Only your instance updates:
    the trial shares your clone.

    The new app is built and signed in a folder of its own first, which
    takes minutes and can fail, and nothing in use has changed by then.
    Then each clone moves, takes its packages and loads its settings with
    the new code. When one does not, every clone goes back to the commit it
    was on. Then the new app takes the old one's place, and the service
    restarts. The app that is open goes on as it is until it is opened
    again: `mac.result` says whether anything was updated, and the app with it.

    `working` says whether the service does the work of a chat or a job. It
    is asked after the build, since one can start in those minutes, and the
    restart would cut it off. The next update then has little left to build.

    An edit of your settings file, which each clone tracks, does not stop
    the update, as `_moved` says. Any other change in a clone does, before
    anything changes.
    """
    if mac.instance != "main":
        return refused(
            mac,
            "not_this_instance",
            "The trial shares your clone. Update it with your own settings,"
            " then restart the trial.",
        )
    service = installed_clone(mac.home, mac.clone)
    if isinstance(service, str):
        return refused(mac, "plist_unreadable", service)
    app = built_app(mac.clone)
    folders = (service,) if app is None else dict.fromkeys((service, mac.clone))
    clones = [_as_it_is(mac, folder) for folder in folders]
    found = [clone for clone in clones if clone is not None]
    newest = None if len(found) < len(clones) else _newest(mac, found)
    if newest is None:
        return 1
    mark = _in_git(mac, service, _UNFINISHED)
    if mark is None:
        return 1
    app_is_old = app is not None and app_revision(app) != newest
    behind = app_is_old or any(clone.commit != newest for clone in found)
    mac.result.update(updated=behind or mark.exists(), new_app=app_is_old)
    if not mac.result["updated"]:
        mac.out.write("You have the newest version.\n")
        return 0
    built = next_app(mac, mac.clone, app, newest) if app and app_is_old else None
    if app_is_old and built is None:
        return 1
    if working():
        return refused(
            mac,
            "working",
            "A chat or a job is running, and an update restarts Lamplighter, so"
            " nothing was updated. Update again when it's done.",
        )
    # Kept until the service has restarted, so an update that was cut off
    # is done again, though its clones may be on the newest commit already.
    mark.touch()
    in_place = _all_moved(mac, found, newest)
    if in_place and app and built:
        in_place = put_in_place(mac, built, app)
    ended = _restarted(mac) if in_place else _all_back(mac, found)
    if ended:
        mark.unlink()
    return 0 if ended and in_place else 1


def _restarted(mac: Mac) -> bool:
    # A service you stopped stays stopped, and starts on the new code.
    if is_loaded(mac, "service"):
        return restart(mac) == 0
    mac.out.write("The service is stopped. It starts on the new version.\n")
    return True


def _as_it_is(mac: Mac, folder: Path) -> _Clone | None:
    # The clone's commit and settings, when they are all it holds of yours.
    changes = _answer(mac, folder, ["git", "status", "--porcelain"])
    if changes is None:
        return None
    others = [entry[3:] for entry in changes.splitlines() if entry not in _EDITED]
    if others:
        refused(
            mac,
            "clone_changed",
            f"The clone at {folder} has changed files besides your settings, so it"
            f" was not updated: {', '.join(others)}. Commit them or put them aside,"
            " then update again.",
        )
        return None
    commit = _answer(mac, folder, ["git", "rev-parse", "HEAD"])
    if commit is None:
        return None
    clone = _Clone(folder, commit.strip(), bool(changes))
    return clone if _lines_put_back(mac, clone) else None


def _lines_put_back(mac: Mac, clone: _Clone) -> bool:
    # An update that was cut off while your lines were out left them noted.
    note = _in_git(mac, clone.folder, _TAKEN_OUT)
    if note is None:
        return False
    if not note.exists():
        return True
    if not clone.edited:
        noted = cast(dict[str, str], json.loads(note.read_text(encoding="utf-8")))
        # The joined file is for the version the clone was moving to.
        text = noted["yours" if noted["on"] == clone.commit else "joined"]
        if not _wrote_settings(mac, clone.folder, text, note):
            return False
        clone.edited = True
        mac.out.write(f"Put your settings back in {clone.folder}.\n")
    note.unlink()
    return True


def _newest(mac: Mac, clones: Sequence[_Clone]) -> str | None:
    # The newest commit of the branch the first clone follows. The first is
    # fetched first, so the others, fetched after it, hold that commit too.
    if not all(ran_well(mac, ["git", "fetch"], c.folder, GIT_S) for c in clones):
        return None
    upstream = ["git", "rev-parse", "@{upstream}"]
    newest = _answer(mac, clones[0].folder, upstream)
    if newest is None:
        return None
    newest = newest.strip()
    for clone in clones:
        line = ["git", "merge-base", "--is-ancestor", "HEAD", newest]
        ran = mac.run(line, clone.folder, GIT_S)
        if ran.status == 1:
            refused(
                mac,
                "clone_ahead",
                f"The clone at {clone.folder} has commits that are not in the newest"
                " version, so nothing was updated. Put them on a branch of their"
                " own, then update again.",
            )
            return None
        if ran.status != 0:
            said_failed(mac, line, ran, GIT_S)
            return None
    return newest


def _all_moved(mac: Mac, clones: Sequence[_Clone], newest: str) -> bool:
    for clone in clones:
        if clone.edited:
            clone.yours = _joined_settings(mac, clone, newest)
            if clone.yours is None:
                return False
        clone.touched = True
        # New code without its packages, or that cannot load your settings,
        # must not be in a clone when the service next starts.
        if not _moved(mac, clone, newest) or not _loads_settings(mac, clone.folder):
            return False
        mac.out.write(f"Updated the clone at {clone.folder}.\n")
    return True


def _moved(mac: Mac, clone: _Clone, newest: str) -> bool:
    # Your lines were joined with the new version's file before the clone
    # moves, so a clash stops the update with nothing changed. The clone then
    # moves with the file as committed, since a fast-forward will not replace
    # a file with changes, and the joined file is written over it.
    folder, yours = clone.folder, clone.yours
    if yours and not _taken_out(mac, clone, yours):
        return False
    if not ran_well(mac, ["git", "merge", "--ff-only", newest], folder, GIT_S):
        return False
    if yours and not _put_in(mac, folder, yours.joined, yours):
        return False
    return ran_well(mac, _SYNC, folder, SYNC_S)


def _taken_out(mac: Mac, clone: _Clone, yours: _Settings) -> bool:
    noted = {"on": clone.commit, "yours": yours.yours, "joined": yours.joined}
    try:
        replace_flushed(yours.note, json.dumps(noted).encode())
    except OSError as error:
        why = f"Your settings could not be copied to {yours.note}: {error.strerror}."
        refused(mac, "write_failed", why)
        return False
    return ran_well(mac, _AS_COMMITTED, clone.folder, GIT_S)


def _put_in(mac: Mac, folder: Path, text: str, yours: _Settings) -> bool:
    if not _wrote_settings(mac, folder, text, yours.copy):
        return False
    yours.note.unlink()
    return True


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
        " so nothing was restarted and the clone goes back to the"
        f" version it had. It said: {lines[-1]}",
    )
    return False


def _all_back(mac: Mac, clones: Sequence[_Clone]) -> bool:
    # The running service is safe on the old code only until its next start,
    # after a crash or a reboot, which would run whatever the clone holds.
    # So each clone goes back to the commit it was on, with your own file.
    # One that cannot does not keep the others from it.
    return all([_back(mac, clone) for clone in clones if clone.touched])


def _back(mac: Mac, clone: _Clone) -> bool:
    folder, yours = clone.folder, clone.yours
    reset = ["git", "reset", "--keep", clone.commit]
    if yours and not _taken_out(mac, clone, yours):
        return False
    if not ran_well(mac, reset, folder, GIT_S):
        return False
    if yours and not _put_in(mac, folder, yours.yours, yours):
        return False
    if not ran_well(mac, _SYNC, folder, SYNC_S):
        return False
    mac.out.write(f"The clone at {folder} is back on the version it had.\n")
    return True


def _joined_settings(mac: Mac, moving: _Clone, target: str) -> _Settings | None:
    clone = moving.folder
    folder = _in_git(mac, clone, _JOIN_FOLDER)
    note = _in_git(mac, clone, _TAKEN_OUT)
    if folder is None or note is None:
        return None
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
        return _Settings(yours, forms[0], joined.output, note)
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


def _in_git(mac: Mac, clone: Path, name: str) -> Path | None:
    # A place in git's own folder of the clone, which git alone knows.
    place = _answer(mac, clone, ["git", "rev-parse", "--git-path", name])
    return None if place is None else clone / place.strip()


def _answer(mac: Mac, clone: Path, line: list[str]) -> str | None:
    # The output of a git line run in the clone, or None when it failed.
    ran = mac.run(line, clone, GIT_S)
    if ran.status == 0:
        return ran.output
    said_failed(mac, line, ran, GIT_S)
    return None
