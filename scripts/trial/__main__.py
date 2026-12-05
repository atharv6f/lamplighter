"""The command line: `uv run python -m scripts.trial <session>`."""

import argparse
import asyncio
import os
import random
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

from lamplighter.app.config import load_config
from scripts.trial.clocks import read_clocks
from scripts.trial.kills_plan import JOBS_FILE, draw_kills
from scripts.trial.macos import pid_in, print_trial, run_command, wifi_device
from scripts.trial.report import Report, open_report
from scripts.trial.sessions.attended import play_attended
from scripts.trial.sessions.attended_on_mac import (
    attended_of,
    attended_wrong,
    sleep_model_said,
    step_writer,
)
from scripts.trial.sessions.attended_on_mac import barrier_of as barrier_of_attended
from scripts.trial.sessions.check import Checked, Mac, run_checks
from scripts.trial.sessions.kills import play_kills
from scripts.trial.sessions.kills_on_mac import (
    JOBS_NAME,
    OnMac,
    barrier_of,
    kills_wrong,
    last_start,
    on_mac,
    put_jobs,
    restart_writer,
    trial_of,
    write_checked,
    write_played,
    your_instance_in_the_way,
)
from tests.store_reading import read_saved

CLONE = Path(__file__).resolve().parents[2]
SESSIONS = ("check", "kills", "attended", "uninstall")
SETTINGS = CLONE / "trial.toml"
LOCAL_SETTINGS = CLONE / "trial-local.toml"
# How long the install has to bring the trial up.
UP_S = 60.0


def main(arguments: list[str]) -> int:
    """Run the session named, and give its exit status: 0 when it passed."""
    parser = argparse.ArgumentParser(prog="python -m scripts.trial")
    parser.add_argument("session", choices=SESSIONS)
    parser.add_argument("--seed", type=int, default=None)
    args = parser.parse_args(arguments)
    if args.session == "uninstall":
        return uninstall()
    if args.session == "kills":
        seed = (
            random.SystemRandom().randrange(2**32) if args.seed is None else args.seed
        )
        return kills(seed)
    if args.session == "attended":
        return attended()
    return check()


def uninstall() -> int:
    """Remove the trial's agent, as `service uninstall` on its settings does."""
    settings = str(CLONE / "trial.toml")
    line = ["lamplighter", "--config", settings, "service", "uninstall"]
    ran = run_command(line, 120.0)
    print(ran.output, end="")
    return 1 if ran.status is None else ran.status


def check() -> int:
    """Run every check, writing and printing each as it ends: 0 when all pass."""
    store = Path(load_config(CLONE / "trial.toml").store.dir)
    mac = Mac(run_command, os.getuid(), CLONE, store, _alive, read_clocks)
    report = open_report(store, "check", datetime.now(UTC))
    print(f"report: {report.path}")
    passed = True
    try:
        for each in run_checks(mac):
            report.add(
                {"check": each.name, "passed": each.fix is None, "found": each.found}
            )
            print(_line(each), flush=True)
            passed = passed and each.fix is None
    finally:
        report.close()
    return 0 if passed else 1


def kills(seed: int) -> int:
    """Kill and kickstart the trial while it works, then check it: 0 when it passed."""
    print(f"seed: {seed}", flush=True)
    mac = on_mac(run_command, load_config(LOCAL_SETTINGS))
    in_the_way = asyncio.run(
        your_instance_in_the_way(Path.home(), CLONE, mac.frame_bytes)
    )
    if in_the_way is not None:
        print(in_the_way)
        return 1
    print("Your own instance has no run open.", flush=True)
    began = datetime.now(UTC)
    report = open_report(mac.store, "kills", began)
    print(f"report: {report.path}", flush=True)
    try:
        return _kills_in(mac, seed, began.strftime("%Y%m%dT%H%M%SZ"), report)
    finally:
        report.close()


def _kills_in(mac: OnMac, seed: int, stamp: str, report: Report) -> int:
    plan = draw_kills(seed, stamp)
    report.add({"seed": seed, "kill_windows": [list(w) for w in plan.kill_windows]})
    put_jobs(mac.store, JOBS_FILE)
    # The trial is stopped and its job taken away however the session ends,
    # so a script that fails part way leaves nothing running or due.
    try:
        if not _installed_and_up(mac, LOCAL_SETTINGS):
            report.add({"installed": False})
            return 1
        first = last_start(mac.store, datetime.now(UTC))
        first_at = first[0] if first else None
        barrier = barrier_of(plan, stamp)
        written = restart_writer(report, first_at)
        played = asyncio.run(play_kills(trial_of(mac), plan, barrier, written))
    finally:
        stopped = _stopped(report, LOCAL_SETTINGS)
        (mac.store / JOBS_NAME).unlink(missing_ok=True)
    write_played(report, played)
    found = write_checked(report, read_saved(mac.store), played.talk)
    return _verdict(report, stopped, [*kills_wrong(played, first_at), *found])


def attended() -> int:
    """Take you through the lid closes and the Wi-Fi drop, then check: 0 on a pass."""
    mac = on_mac(run_command, load_config(SETTINGS))
    began = datetime.now(UTC)
    report = open_report(mac.store, "attended", began)
    print(f"report: {report.path}", flush=True)
    try:
        return _attended_in(mac, began.strftime("%Y%m%dT%H%M%SZ"), report)
    finally:
        report.close()


def _attended_in(mac: OnMac, stamp: str, report: Report) -> int:
    listed = run_command(["networksetup", "-listallhardwareports"], 10.0).output
    device = wifi_device(listed)
    if device is None:
        print("This Mac has no Wi-Fi device that networksetup names.")
        return 1
    zone = datetime.now().astimezone().tzinfo or UTC
    att = attended_of(mac, device, Path.home(), zone)
    # As in `kills`, the trial is stopped and its job taken away however
    # the session ends.
    try:
        if not _installed_and_up(mac, SETTINGS):
            report.add({"installed": False})
            return 1
        played = asyncio.run(
            play_attended(att, stamp, barrier_of_attended(stamp), step_writer(report))
        )
    finally:
        stopped = _stopped(report, SETTINGS)
        (mac.store / JOBS_NAME).unlink(missing_ok=True)
    report.add({"quiet": played.quiet, "barrier_ended": played.barrier_ended})
    for line in sleep_model_said(played.steps):
        print(line)
    found = write_checked(report, read_saved(mac.store), played.talk)
    return _verdict(report, stopped, [*attended_wrong(played), *found])


def _verdict(report: Report, stopped: bool, wrong: list[str]) -> int:
    for line in wrong:
        print(f"FAIL  {line}")
    passed = stopped and not wrong
    report.add({"passed": passed})
    print("pass" if passed else "The session failed.")
    return 0 if passed else 1


def _stopped(report: Report, settings: Path) -> bool:
    # Said at once, as a session that fails part way ends right after it.
    stop = ["lamplighter", "--config", str(settings), "service", "stop"]
    ran = run_command(stop, 120.0)
    report.add({"stopped": ran.status == 0})
    if ran.status != 0:
        print(f"FAIL  the trial did not stop politely: {ran.output.strip()}")
    return ran.status == 0


def _installed_and_up(mac: OnMac, settings: Path) -> bool:
    install = ["lamplighter", "--config", str(settings), "service", "install"]
    ran = run_command(install, 120.0)
    print(ran.output, end="")
    if ran.status != 0:
        return False
    for _ in range(int(UP_S)):
        pid = pid_in(print_trial(mac.run, mac.uid).output)
        start = last_start(mac.store, datetime.now(UTC))
        if pid is not None and start is not None and start[1] == pid:
            return True
        time.sleep(1.0)
    print("The trial did not come up within a minute of its install.")
    return False


def _line(checked: Checked) -> str:
    if checked.fix is None:
        return f"pass  {checked.name}: {checked.found}"
    return f"FAIL  {checked.name}: {checked.found}. To fix: {checked.fix}"


def _alive(pid: int) -> bool:
    # As `kill -0`: the signal is only checked, never sent.
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
