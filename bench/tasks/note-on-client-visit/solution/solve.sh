#!/bin/bash
set -eu
cd /app
mkdir -p notes
printf '%s\n' 'Status: draft' '2026-06-11' '' 'At 14:00 two people from the client visit; we meet them in room 4, kept free from 13:00.' > notes/2026-06-11-client-visit.md
