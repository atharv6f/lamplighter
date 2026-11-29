#!/bin/bash
set -eu
cd /app
mkdir -p notes
printf '%s\n' 'Status: draft' '2026-03-03' '' 'We move to Building C, fourth floor. Hale Movers come at 7 in the morning; pack and label your crates by 27 February.' > notes/2026-03-03-office-move.md
