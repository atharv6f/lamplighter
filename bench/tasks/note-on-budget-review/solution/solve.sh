#!/bin/bash
set -eu
cd /app
mkdir -p notes
printf '%s\n' 'Status: draft' '2026-09-15' '' 'Omar Haddad led it. The travel budget falls to 12,000 dollars; training keeps its budget.' > notes/2026-09-15-budget-review.md
