#!/bin/bash
set -eu
cd /app
mkdir -p notes
printf '%s\n' 'Status: draft' '2026-11-02' '' 'The car park takes ParkWell permits from today and the old cards stop. Staff park on Level 2.' > notes/2026-11-02-parking-change.md
