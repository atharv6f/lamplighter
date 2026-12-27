"""The queue of checks that need a Mac: `uv run python -m scripts.mac_checks`.

Several branches are worked on at once, and there is one Mac. Each asks for
the checks of one commit, and they take turns:

    uv run python -m scripts.mac_checks add <commit> app pictures --asked-by <name>
    uv run python -m scripts.mac_checks run mac
    uv run python -m scripts.mac_checks show mac

`run` checks one commit after another, in a copy of the code that belongs to
the queue, until none waits. The screen tests have a line of their own, `run
machine`, and press buttons in a virtual machine. No check calls a model, and
no check takes this Mac's screen, pointer or keyboard.
"""
