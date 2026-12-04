#!/bin/bash
set -eu
cd /app
mkdir -p notes
printf '%s\n' 'Status: draft' '2026-05-20' '' 'At 10:30 the alarm sounds. Take the stairs and gather in car park B, where Lena Fischer counts us.' > notes/2026-05-20-fire-drill.md
