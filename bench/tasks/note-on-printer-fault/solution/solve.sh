#!/bin/bash
set -eu
cd /app
mkdir -p notes
printf '%s\n' 'Status: draft' '2026-03-11' '' 'PR-22 is out until Tomas Brandt fits a new fuser part on 13 March. Print on PR-31 meanwhile.' > notes/2026-03-11-printer-fault.md
