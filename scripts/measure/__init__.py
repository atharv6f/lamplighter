"""The measurements of checks, repairs and undo that only a run on a Mac can settle.

Each is a module run from the repo's root with
`uv run python -m scripts.measure.<name>`. It prints what it saw, the rule
it is held to, and PASS or FAIL. Each that runs a chat, an undo, a check or
the service does so on a store and folders of its own, in a new temporary
folder, so none touches your store or your work folder. The copy's cost
only reads your work folder, and the claim check against the bench reads
copies of the bench's stores.
"""
