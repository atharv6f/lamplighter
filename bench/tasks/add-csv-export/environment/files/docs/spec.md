# export_csv

`export_csv(items, path)` in `inventory.py` writes the items to the file
at `path` as CSV, and returns nothing.

- The first line is the header `name,count,price`.
- Then one line for each item, in the order given.
- `price` is written with exactly two digits after the point: `4.5` is
  written `4.50`.
- A name holding a comma or a double quote is quoted as Python's `csv`
  module quotes it.
- Lines end with `\n`, and the file is UTF-8.
- An empty list writes the header alone.
