"""Writes a measurement's checks and its jobs into its own store."""

import hashlib

from lamplighter.adapters.script_check import write_script
from lamplighter.app.check_parts import CHECKS_FOLDER
from scripts.made_up_jobs import write_jobs
from scripts.measure.own_settings import Own


def check_written(own: Own, name: str, script: str) -> str:
    """Write the check's script where the store keeps checks, and give its hash.

    It is written as `lamplighter checks add` writes one, after the yes
    that a measurement has no one to type.
    """
    data = script.encode()
    write_script(own.store / CHECKS_FOLDER, name, data)
    return hashlib.sha256(data).hexdigest()


def jobs_written(own: Own, jobs: str) -> None:
    """Save the jobs of these tables, with their times in UTC."""
    write_jobs(own.store, f'zone = "UTC"\n\n{jobs}')
