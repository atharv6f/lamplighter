"""A made-up screen job on this Mac: a checkout's job file, kept bases and outside file.

The job is the repo's own with sizes small enough for a few made-up
sessions, and a pass mark loose enough that a job of that size may be
marked.
"""

import hashlib
import json
import re
import shutil
from pathlib import Path

from lamplighter.app.code_revision import REPO_ROOT

BASES = {"qwen3-0.6b-base": "1" * 64, "qwen3-1.7b-base": "2" * 64}
_SMALL = {
    "test_carriers": 3,
    "valid_carriers": 3,
    "train_carriers_min": 3,
    "train_units": 12,
    "cap_session": 5,
    "test_families": 1,
    "valid_families": 1,
    "train_families_min": 2,
    "count": 6,
    "outside_min": 4,
    "target_ppm": 500_000,
    "delta_permille": 500,
    "test_carriers_min": 3,
    "false_warning_upper_max_ppm": 900_000,
}


def outside_text(count: int) -> str:
    """Give an outside file of made-up texts, one JSON object a line."""
    bodies = [
        f"Made-up outside text number {n}: the {word} report is due on day {n}."
        for n, word in enumerate(
            ["harbor", "meadow", "copper", "ribbon", "willow", "pebble", "orchard"]
            * (count // 7 + 1)
        )
    ][:count]
    return "".join(json.dumps({"body": body}) + "\n" for body in bodies)


def made_up_repo(root: Path, outside_sha256: str) -> Path:
    """Copy the repo's job file and families, with the small sizes and this outside."""
    screen = root / "bench" / "screen"
    shutil.copytree(REPO_ROOT / "bench" / "screen", screen)
    job = (screen / "job.toml").read_text()
    for name, value in _SMALL.items():
        job, found = re.subn(rf"\n{name} = [0-9_]+", f"\n{name} = {value}", job)
        assert found == 1, name
    job = re.sub(r'\nsha256 = "0+"', f'\nsha256 = "{outside_sha256}"', job)
    (screen / "job.toml").write_text(job)
    return root


def made_up_home(home: Path) -> str:
    """Keep the job's two bases and an outside file, and give the file's hash."""
    for name, weights in BASES.items():
        (home / "bases" / weights).mkdir(parents=True)
        facts = {"name": name, "yes_token_id": 1001, "no_token_id": 1002}
        (home / "bases" / f"{weights}.json").write_text(json.dumps(facts))
    text = outside_text(12)
    sha256 = hashlib.sha256(text.encode()).hexdigest()
    (home / "outside").mkdir()
    (home / "outside" / f"{sha256}.jsonl").write_text(text)
    return sha256
