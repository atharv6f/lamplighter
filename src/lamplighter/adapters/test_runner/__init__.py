"""Running a repository's tests behind a wall, with a recorder of the lines they ran."""

from pathlib import Path

# The recorder's source. The runner copies it into each run's scratch as
# `sitecustomize.py`, which every Python of the run loads at its start.
RECORDER = str(Path(__file__).with_name("sitecustomize.py"))

__all__ = ["RECORDER"]
