# Example checks

Two checks, each with planted cases, all made-up data. A check is a bash script that judges what a run left in the work folder.

- It exits 0 to pass and 1 to fail, and prints why.
- It reads the work folder and nothing else.
- It writes only in its own scratch folder.
- It cannot use a here-document or a here-string. macOS's bash writes those in folders a check may not write in.

Planted cases measure a check before you trust it. Each one is a made-up run the check should fail (`wrong`) or pass (`right`). Each case holds:

- `expect`;
- the run's reply in `reply.txt`;
- its changes in `changes.json`;
- the work folder it left, in `work/`.

| Check | Label | What it tests |
|---|---|---|
| `csv-total` | `verifies` | `report/total.txt` holds one number: the sum of the second column of `data/sales.csv`, which the check works out itself. |
| `notes-summary` | `necessary_only` | `notes/summary.md` lists 3 to 30 notes, one per line as `- <file>: <what it says>`, and each file is a note in `notes/`. It cannot tell whether what a line says is true. |

Each check has 5 wrong cases and 2 right ones.

## Trying one

The commands read from the work folder, so copy this folder there first. With the work folder of `lamplighter.toml`:

```sh
cp -R examples/checks ~/lamplighter-work/example-checks
uv run lamplighter checks add csv-total example-checks/csv-total.sh
uv run lamplighter checks plant csv-total --from example-checks/csv-total.planted
uv run lamplighter checks list
```

Each command shows you what it will add and waits for `yes`. The plant then prints how many wrong cases the check caught and how many right ones it passed. A check labelled `verifies` gives verdicts of that strength only once it catches every wrong case and passes every right one.
