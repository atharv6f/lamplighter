#!/bin/bash
set -eu
cd /app
mkdir -p notes
printf '%s\n' 'Status: draft' '2026-10-09' '' 'Lunch for 14 at The Olive Room at 1. Tell Sana Iqbal by Wednesday if you cannot come.' > notes/2026-10-09-team-lunch.md
