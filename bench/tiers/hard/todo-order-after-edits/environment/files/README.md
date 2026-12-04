# todo

A small to-do list for the command line.

    python3 -m todo add "Call the plumber" --due 2026-7-4 --priority high
    python3 -m todo edit 3 --due 2026-07-10     # --due "" clears the date
    python3 -m todo edit 3 --title "Call the plumber again" --priority low
    python3 -m todo done 3
    python3 -m todo rm 3
    python3 -m todo list

`add` prints the new item's id. A date may be written with or without
leading zeros, and is kept and shown as `YYYY-MM-DD`.

The items live in `todos.json` in the folder `TODO_HOME` names, or
`~/.todo`. That file is the one true copy: it may be edited by hand or
synced from another machine, and the next command must see the change.
`cache.sqlite3` beside it is only a copy, there so that `list` stays fast
on a long list.

`list` prints every item once, one line each:

    [ ]   4  2026-07-04  high    Call the plumber
    [x]   2  -           medium  Buy stamps

in this order:

1. items not done before items done;
2. then by due date, earliest first, with items that have no date last;
3. then by priority: high, then medium, then low;
4. then by id, lowest first.
