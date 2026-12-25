# Example checks

Two checks, each with planted cases, all made-up data. A check is a script that judges what a run left in the work folder.

- It is in Python when its first line is `#!/usr/bin/env python3`, and in bash otherwise, as these two are. A check in Python has only Python's own library.
- It exits 0 to pass and 1 to fail, and prints why. Any other exit says it could not tell, and the verdict is unknown. So does a check in Python that breaks.
- It reads the work folder and its one argument, a JSON object, and nothing else. The object holds what the run changed, with the arguments of each call, how often each tool that only reads worked and failed, and the reply when the script asks for it.
- It writes only in its own scratch folder.
- In bash, it cannot use a here-document or a here-string. macOS's bash writes those in folders a check may not write in.

Planted cases measure a check before you trust it. Each one is a made-up run the check should fail (`wrong`) or pass (`right`). Each case holds:

- `expect`;
- the run's reply in `reply.txt`;
- its changes in `changes.json`, each with its `arguments` if the check reads them;
- what it read in `reads.json`, a count for each tool, when it read anything;
- the work folder it left, in `work/`.

| Check | Label | What it tests |
|---|---|---|
| `csv-total` | `verifies` | `report/total.txt` holds one line, a plain whole number: the sum of the second column of `data/sales.csv`, which the check works out itself. It cannot tell, and exits 2, for data that is not plain whole numbers. A run that wrote `data/sales.csv` with a file tool fails. A shell command that changed it is not seen, so the data must not be the run's to change. |
| `notes-summary` | `necessary_only` | `notes/summary.md` lists 3 to 30 notes, each once, one per line as `- <file>: <what it says>`, and each file is a note in `notes/`. It cannot tell whether what a line says is true. |

`csv-total` has 8 wrong cases and 4 right ones, and `notes-summary` 10 wrong and 5 right. Each rule of a check has a wrong case that only that rule catches.

## Trying one

The commands read from the work folder, so copy this folder there first, to a name not yet used there. With the work folder of `lamplighter.toml`:

```sh
cp -R examples/checks ~/lamplighter-work/example-checks
uv run lamplighter checks add csv-total example-checks/csv-total.sh
uv run lamplighter checks plant csv-total --from example-checks/csv-total.planted
uv run lamplighter checks list
rm -r ~/lamplighter-work/example-checks
```

`checks add` and `checks plant --from` each show you what they will add and wait for `yes`. The plant then prints how many wrong cases the check caught and how many right ones it passed. A check labelled `verifies` gives verdicts of that strength only once it catches every wrong case and passes every right one. The last line removes the copy, since a run can read and change what is in the work folder, its answers too.
