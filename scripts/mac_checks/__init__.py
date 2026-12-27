"""The queue of checks that need a Mac: `uv run python -m scripts.mac_checks`.

Several branches are worked on at once, and there is one Mac. Each asks for
the checks of one commit, and they take turns:

    uv run python -m scripts.mac_checks add <commit> app pictures --asked-by <name>
    uv run python -m scripts.mac_checks run
    uv run python -m scripts.mac_checks show

`run` checks each commit in a copy of the code that belongs to the queue,
two commits at a time, until none waits. No check calls a model, and no
check takes the screen, the pointer or the keyboard.
"""
