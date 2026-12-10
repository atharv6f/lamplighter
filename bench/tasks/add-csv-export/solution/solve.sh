#!/bin/bash
set -eu
cd /app
cat >> inventory.py <<'END'


def export_csv(items, path):
    """Write the items to `path` as docs/spec.md describes."""
    import csv

    with open(path, "w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(["name", "count", "price"])
        for item in items:
            writer.writerow([item.name, item.count, f"{item.price:.2f}"])
END
