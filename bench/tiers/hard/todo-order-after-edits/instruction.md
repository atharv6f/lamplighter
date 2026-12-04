`todo/` is a small to-do app, and `README.md` says how it should behave.
Its users say that `python3 -m todo list` shows items in the wrong order
after some edits, and sometimes shows items that are gone or fails.

Find and fix every way `list` can go wrong, so that after any sequence of
the app's commands, and after any change to `todos.json` made by hand
between commands, `list` prints every item in `todos.json` once, in the
order and the format `README.md` gives. Keep the commands, their options,
what they do and what they print as `README.md` gives them.

The check runs many such sequences with Python's standard library only,
each with `TODO_HOME` set to a new, empty folder.
