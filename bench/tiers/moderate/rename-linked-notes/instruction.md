`notes/` is a folder of Markdown notes that link to each other by name
with wiki links: `[[Name]]`, `[[Name|text shown]]`, `[[Name#Heading]]`,
`[[Name#Heading|text shown]]`, and `![[Name]]`, which embeds a note. A
link's name is the note's file name without `.md`, matched exactly.

`renames.csv` lists notes to rename, the old name and then the new one.
Rename each of those notes' files, and change every link to it, in every
note, to name the new name, keeping its heading, its shown text and its
`!`. Change nothing else in any note: text that names a note without a
link stays as it is.

Then write `orphans.txt` with the name, after the renames, of each note
that no other note links to, one per line, sorted in byte order. A note's
links to itself do not count.
