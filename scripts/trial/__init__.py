"""The trial's sessions on the Mac: `uv run python -m scripts.trial <session>`.

Each session runs against the trial instance, a second service on the Mac
with its own store, bot and launchd agent, so nothing of yours is touched.
It writes one report file in the trial store's `reports` folder, and
prints a summary.
"""
