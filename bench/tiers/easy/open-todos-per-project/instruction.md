`notes/` holds a week of Markdown notes. In each note, a level two
heading such as `## Garden shed` starts a project, and everything up to
the next level one or level two heading belongs to it, `###` subheadings
included. The same project can appear in several notes.

Count the open to-do items of each project across all the notes. An open
item is a list line `- [ ] ...`, indented or not. A line `- [x] ...` or
`- [X] ...` is done, and a line inside a fenced code block (between two
lines of three backticks) is not an item at all.

Write `open.csv` with the header `project,open` and one row per project
that has a heading in any note, even when it has no open item: its name
as the heading writes it, then the count. Sort the rows by project name
in byte order, as `LC_ALL=C sort` sorts.
