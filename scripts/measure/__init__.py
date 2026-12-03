"""The measurements of checks, repairs and undo that only a run on a Mac can settle.

Each is a module run from the repo's root with
`uv run python -m scripts.measure.<name>`. It prints what it saw, the rule
it is held to, and PASS or FAIL. All but the copy's cost work on a store
and folders of their own, in a new temporary folder, so none touches your
store or your work folder.
"""
