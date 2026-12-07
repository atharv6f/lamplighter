#!/bin/bash
set -eu
cd /app
mkdir -p notes
printf '%s\n' 'Status: draft' '2026-06-24' '' 'Return the library books by 24 June: leave them with Ana Silva at the front desk.' > notes/2026-06-24-library-books.md
