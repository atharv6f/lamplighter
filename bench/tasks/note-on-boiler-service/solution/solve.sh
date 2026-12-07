#!/bin/bash
set -eu
cd /app
mkdir -p notes
printf '%s\n' 'Status: draft' '2026-06-09' '' 'At 08:00 the boiler service starts; no hot water until noon. Use the kitchen on floor 3.' > notes/2026-06-09-boiler-service.md
