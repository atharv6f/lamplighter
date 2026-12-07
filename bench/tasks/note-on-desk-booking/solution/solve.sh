#!/bin/bash
set -eu
cd /app
mkdir -p notes
printf '%s\n' 'Status: draft' '2026-06-15' '' 'From 15 June, book desks in DeskBook a day at a time, by Friday for the week after.' > notes/2026-06-15-desk-booking.md
