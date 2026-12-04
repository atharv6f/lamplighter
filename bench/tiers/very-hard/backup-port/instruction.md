`bk/` is a small backup tool written in bash: `bk/bk` and the scripts in
`bk/lib/`. It takes snapshots of folders, hard-linking each file that did
not change since the last snapshot, writes a manifest for each, prunes
old snapshots by a retention rule, and verifies, restores and compares
snapshots. The scripts are its only description.

Port it to Python. Write `bk.py` in the working folder so that
`python3 bk.py ARGS` does exactly what `bash bk/bk ARGS` does when run in
the same folder with the same environment, including `BK_CONFIG` and
`BK_NOW`: the same standard output, the same standard error, the same exit
code, and the same files made, changed, hard-linked or removed, with the
same bytes, permission bits and modification times, and the same files
sharing an inode. Only a manifest's own modification time, and the times
of folders and symbolic links, may differ.

Use Python's standard library only, and start no other program, process
or thread: the check runs `bk.py` where none can be started. It compares the two
tools on many made-up sources and sequences of commands, run as an
ordinary user. File names in them hold spaces, quotes, tabs, glob
characters, leading dashes, non-ASCII letters and line breaks. Configs
have odd spacing, comments, Windows line endings and mistakes. Snapshots
are tampered with between commands, and the clock sometimes goes back.
